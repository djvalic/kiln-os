// SPDX-License-Identifier: GPL-3.0-or-later
/*
 * /init of the Creator 5 bring-up kernel's built-in initramfs.
 *
 * The bring-up kernel is started from RAM by chainload (no eMMC write) and
 * has to stay small (chainload: 8 MiB image at 0x80f00000, unpacked below
 * it), so the root file system comes from the USB stick instead:
 *
 *   1. arm the hardware watchdog (60 s): if nothing pets it from here on,
 *      the board resets into stock (the SPL boots the stock kernel);
 *   2. wait for the USB stick, mount its first partition read-only;
 *   3. loop-mount kiln-c5/root.squashfs from it, read-only;
 *   4. move /dev, /proc, /sys and the stick into it, switch to it and run
 *      its /etc/c5-init (which starts a process that pets the watchdog).
 *
 * The command line can choose another root on the stick and what runs in it:
 *   c5.src=PART    the image's file system: an eMMC partition by its
 *                  /dev name (mmcblk0p7, the userdata partition), ext4,
 *                  mounted read-write (the system on top mounts it too),
 *                  in place of the USB stick; kiln-c5/ on it as on the
 *                  stick (docs/creator5/recovery-os.md: the recovery OS's
 *                  test start, which writes no slot)
 *   c5.root=FILE   image in kiln-c5/ (default root.squashfs)
 *   c5.stick=DIR   where the stick goes in the new root (default /mnt/stick)
 *   c5.init=PATH   what runs there (default /etc/c5-init)
 * Kiln OS's own root (bring-up.md) has no /etc/c5-init: a script on the stick
 * (kiln-pre-init.sh) prepares it and starts its init.
 *
 * Any failure: print why, wait 10 s, reboot (back to stock). Nothing here
 * writes to the eMMC or the stick (c5.src: the partition is mounted
 * read-write, for the system on top).
 *
 * Built static with the Buildroot toolchain (creator5/mkinitramfs.sh).
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/loop.h>
#include <linux/reboot.h>
#include <linux/watchdog.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <unistd.h>

#define NEWROOT		"/newroot"
#define STICK		"/stick"
#define IMAGE_DIR	STICK "/kiln-c5/"
#define WDT_TIMEOUT	60
#define STICK_WAIT	30	/* seconds for the USB stick to appear */

static void say(const char *fmt, ...)
{
	char buf[256];
	va_list ap;
	int fd, n;

	va_start(ap, fmt);
	n = vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);
	if (n < 0)
		return;
	if (n >= (int)sizeof(buf))
		n = sizeof(buf) - 1;
	fd = open("/dev/kmsg", O_WRONLY);
	if (fd >= 0) {
		(void)!write(fd, buf, n);
		close(fd);
	}
	fd = open("/dev/console", O_WRONLY);
	if (fd >= 0) {
		(void)!write(fd, buf, n);
		(void)!write(fd, "\n", 1);
		close(fd);
	}
}

static void fail(const char *what)
{
	say("c5-init: %s: %s; rebooting into stock in 10 s", what, strerror(errno));
	sleep(10);
	sync();
	reboot(LINUX_REBOOT_CMD_RESTART);
	for (;;)
		pause();
}

static void arm_watchdog(void)
{
	int t = WDT_TIMEOUT, fd = open("/dev/watchdog", O_WRONLY);

	if (fd < 0) {
		say("c5-init: no /dev/watchdog (%s): a hang will need a power cycle",
		    strerror(errno));
		return;
	}
	if (ioctl(fd, WDIOC_SETTIMEOUT, &t) < 0)
		say("c5-init: watchdog timeout not set (%s)", strerror(errno));
	ioctl(fd, WDIOC_GETTIMEOUT, &t);
	ioctl(fd, WDIOC_KEEPALIVE, 0);
	/* Closed without the magic 'V': it keeps running, and the root's
	 * watchdog daemon opens it again and pets it. */
	close(fd);
	say("c5-init: watchdog armed, %d s", t);
}

/* Value of KEY= on the kernel command line, or def */
static const char *arg(const char *key, const char *def)
{
	static char line[1024], val[4][256];
	static int n;
	char *p, *e;
	int fd, len;

	fd = open("/proc/cmdline", O_RDONLY);
	if (fd < 0)
		return def;
	len = read(fd, line, sizeof(line) - 1);
	close(fd);
	if (len <= 0)
		return def;
	line[len] = 0;
	for (p = line; (p = strstr(p, key)); p++) {
		if (p != line && p[-1] != ' ')
			continue;
		p += strlen(key);
		for (e = p; *e && *e != ' ' && *e != '\n'; e++)
			;
		if (n >= 4 || e - p >= (int)sizeof(val[0]))
			return def;
		memcpy(val[n], p, e - p);
		val[n][e - p] = 0;
		return val[n++];
	}
	return def;
}

static int loop_attach(const char *file)
{
	struct loop_info64 info;
	char dev[32];
	int ctl, n, lfd, ffd;

	ctl = open("/dev/loop-control", O_RDWR);
	if (ctl < 0)
		return -1;
	n = ioctl(ctl, LOOP_CTL_GET_FREE);
	close(ctl);
	if (n < 0)
		return -1;
	snprintf(dev, sizeof(dev), "/dev/loop%d", n);
	ffd = open(file, O_RDONLY);
	if (ffd < 0)
		return -1;
	lfd = open(dev, O_RDONLY);
	if (lfd < 0 || ioctl(lfd, LOOP_SET_FD, ffd) < 0)
		return -1;
	memset(&info, 0, sizeof(info));
	info.lo_flags = LO_FLAGS_READ_ONLY;
	ioctl(lfd, LOOP_SET_STATUS64, &info);
	close(ffd);
	return n;
}

int main(void)
{
	char dev[32], image[320], stickdir[300], srcdev[48];
	const char *root, *stick, *next, *src;
	struct stat st;
	int i, n;

	mkdir("/dev", 0755);
	mkdir("/proc", 0555);
	mkdir("/sys", 0555);
	mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sysfs", "/sys", "sysfs", 0, NULL);
	say("c5-init: Creator 5 bring-up initramfs");

	arm_watchdog();

	src = arg("c5.src=", NULL);
	mkdir(STICK, 0755);
	if (src) {
		snprintf(srcdev, sizeof(srcdev), "/dev/%s", src);
		if (strchr(src, '/') || strncmp(src, "mmcblk0p", 8))
			fail("c5.src is not an eMMC partition (mmcblk0pN)");
		for (i = 0; i < STICK_WAIT * 2 && stat(srcdev, &st) < 0; i++)
			usleep(500000);
		if (mount(srcdev, STICK, "ext4", MS_NOATIME, NULL) < 0)
			fail("mounting c5.src");
		say("c5-init: images from %s (ext4)", srcdev);
	} else {
		for (i = 0; i < STICK_WAIT * 2 && stat("/dev/sda1", &st) < 0; i++)
			usleep(500000);
		if (mount("/dev/sda1", STICK, "vfat", MS_RDONLY, "iocharset=utf8") < 0 &&
		    mount("/dev/sda", STICK, "vfat", MS_RDONLY, "iocharset=utf8") < 0)
			fail("mounting the USB stick");
	}

	root = arg("c5.root=", "root.squashfs");
	stick = arg("c5.stick=", "/mnt/stick");
	next = arg("c5.init=", "/etc/c5-init");
	snprintf(image, sizeof(image), IMAGE_DIR "%s", root);
	n = loop_attach(image);
	if (n < 0)
		fail("attaching the root image");
	snprintf(dev, sizeof(dev), "/dev/loop%d", n);
	mkdir(NEWROOT, 0755);
	if (mount(dev, NEWROOT, "squashfs", MS_RDONLY, NULL) < 0)
		fail("mounting the root image");
	say("c5-init: root %s from %s, stick on %s, next %s", dev, image, stick, next);

	if (mount("/dev", NEWROOT "/dev", NULL, MS_MOVE, NULL) < 0 ||
	    mount("/proc", NEWROOT "/proc", NULL, MS_MOVE, NULL) < 0 ||
	    mount("/sys", NEWROOT "/sys", NULL, MS_MOVE, NULL) < 0 ||
	    (snprintf(stickdir, sizeof(stickdir), NEWROOT "%s", stick),
	     mount(STICK, stickdir, NULL, MS_MOVE, NULL) < 0))
		fail("moving mounts into the root");

	/* switch_root: the initramfs stays in memory (it is a few hundred KB) */
	if (chdir(NEWROOT) < 0 || mount(".", "/", NULL, MS_MOVE, NULL) < 0 ||
	    chroot(".") < 0 || chdir("/") < 0)
		fail("switching root");
	execl(next, next, (char *)NULL);
	fail("starting the next init");
	return 1;
}
