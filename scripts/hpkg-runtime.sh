# Sourced by build-hpkg.sh. Bind the install path, dependency and command
# to the same version. A forced target must never silently fall back.
select_package_python() {
	case "${HAIKODE_PACKAGE_PYTHON:-}" in
		"") versions="3.14 3.10" ;;
		3.14|3.10) versions=$HAIKODE_PACKAGE_PYTHON ;;
		*) echo "HAIKODE_PACKAGE_PYTHON must be 3.14 or 3.10" >&2; return 1 ;;
	esac
	for version in $versions; do
		if command -v "python$version" >/dev/null 2>&1; then
			PYTHON="python$version"
			PYTHON_LIB_DIR="lib/$PYTHON/vendor-packages"
			return 0
		fi
	done
	echo "Missing versioned Python command for HPKG target ($versions)" >&2
	return 1
}

write_package_launcher() {
	printf '#!/bin/sh\nset -eu\nruntime=%s\n' "$PYTHON"
	cat <<'LAUNCHER'
if ! command -v "$runtime" >/dev/null 2>&1; then
	echo "haikode: this package requires $runtime; check the HPKG installation" >&2
	exit 127
fi

DEV_TREE="${HAIKODE_HOME:-${HAI_HOME:-}}"
if [ -n "$DEV_TREE" ]; then
	export PYTHONPATH="$DEV_TREE${PYTHONPATH:+:$PYTHONPATH}"
	exec "$runtime" -m haikode "$@"
fi
# Ignore the caller's project directory, user site and inherited PYTHONPATH.
exec "$runtime" -I -m haikode "$@"
LAUNCHER
}
