#!/bin/sh
# Temporary: after the README's commands, does everything work? Runs as a normal user.
export PATH="$HOME/.local/bin:$PATH" OPENTEX_NO_DESKTOP_ENTRY=1
opentex --version || exit 1
opentex doctor
command -v pdflatex || opentex install-tex
mkdir -p /tmp/t && cd /tmp/t || exit 1
for t in $(opentex templates | awk '{print $1}'); do
  opentex new "$t" -t "$t" -d /tmp/t >/dev/null 2>&1
  if opentex compile "/tmp/t/$t" >"$t.log" 2>&1; then echo "RESULT $t ok"; else echo "RESULT $t FAILED: $(grep -iE 'not found|error|missing' "$t.log" | head -3 | tr '\n' ' ' | cut -c1-260)"; fi
done
command -v timeout >/dev/null || exit 0
if command -v xvfb-run >/dev/null; then xvfb-run -a timeout 20 opentex /tmp/t/article >gui.log 2>&1; else echo "no X here"; QT_QPA_PLATFORM=offscreen timeout 20 opentex /tmp/t/article >gui.log 2>&1; fi
echo "RESULT window exit $? (124 = it stayed open)"; tail -5 gui.log
