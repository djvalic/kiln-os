# The recovery's banner at every login (SSH and the serial console): what
# this is, why it runs and the way back to the main system. A command run
# over SSH (neptune-flash's streams) is no login shell and prints nothing.
[ -x /usr/lib/neptune/banner ] && /usr/lib/neptune/banner show
