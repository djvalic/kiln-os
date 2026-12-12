Kiln OS boot partition (Elegoo Neptune 4 Max; the layout is Neptune OS's)

neptune.conf          your settings (start from neptune.conf.example)
authorized_keys       SSH public keys allowed to log in as root (one per line),
                      for the main system and the recovery. No key is built in.
bootstate.txt         A/B slot state, written by U-Boot and Linux. Do not edit
                      unless you know why (SLOT=a|b, TRY=, BOOTCOUNT=0).
dropbear_ed25519_host_key   the recovery's SSH host key (made on its first boot)

Serial console: front USB-C, 1500000 8N1.
