# The recovery OS's content ID (sourced by board/common/recovery/post-build.sh
# and board/creator5-recovery/post-build.sh; docs/recovery-os.md, "Updates").
# recovery_content_id TARGET [PATH...]: sha256 over every path, mode and
# content in TARGET (links: their target), except /etc/ad5x-release (the
# build date), /etc/ad5x-recovery-id itself and the PATHs given (./path,
# files whose build isn't reproducible: the caller puts what they are
# built from in the tree instead); its first 16 hex digits go into
# TARGET/etc/ad5x-recovery-id.
recovery_content_id() {
	rci_t=$1; shift
	rm -f "$rci_t/etc/ad5x-recovery-id"
	id=$(cd "$rci_t" && find . ! -path ./etc/ad5x-release ! -path ./etc/ad5x-recovery-id \
			\( -type f -o -type l \) | LC_ALL=C sort | while IFS= read -r f; do
		for x in "$@"; do [ "$f" = "$x" ] && continue 2; done
		if [ -L "$f" ]; then
			printf '%s l %s\n' "$f" "$(readlink "$f")"
		else
			printf '%s %s %s\n' "$f" "$(stat -c %a "$f")" "$(sha256sum < "$f" | cut -d' ' -f1)"
		fi
	done | sha256sum | cut -c1-16)
	echo "$id" > "$rci_t/etc/ad5x-recovery-id"
	echo "post-build: recovery content ID $id"
}
