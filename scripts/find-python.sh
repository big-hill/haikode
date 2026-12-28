# Source tools can use any Python 3.10+ without an installed haikode module.
# Prefer 3.14 and tolerate a missing or outdated unversioned command.
find_python() {
	for candidate in python3.14 python3 python3.13 python3.12 python3.11 python3.10; do
		command -v "$candidate" >/dev/null 2>&1 || continue
		if [ "$candidate" = python3 ]; then
			python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 10))' || continue
		fi
		echo "$candidate"
		return 0
	done
	return 1
}
