#!/bin/sh
# Runs blood-touchstone on the example files (made by make-examples.py from circuit models).
set -eu
cd "$(dirname "$0")"
bin=../blood-touchstone
echo '$ blood-touchstone antenna.s1p'; $bin antenna.s1p
echo; echo '$ blood-touchstone antenna.s1p --band 23GHz:33GHz --threshold -15dB'; $bin antenna.s1p --band 23GHz:33GHz --threshold -15dB
echo; echo '$ blood-touchstone filter.s2p --param S21 --threshold -3dB'; $bin filter.s2p --param S21 --threshold -3dB
echo; echo '$ blood-touchstone . --csv'; $bin . --csv
echo; echo '$ blood-touchstone . --json'; $bin . --json
