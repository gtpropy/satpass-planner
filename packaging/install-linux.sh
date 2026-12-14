#!/bin/sh
# Adds SatPass Planner to your applications menu (current user only, no root needed).
set -e
here=$(cd "$(dirname "$0")" && pwd)
target="$HOME/.local/share/satpass-planner"
mkdir -p "$target" "$HOME/.local/share/applications"
cp "$here/SatPassPlanner" "$here/icon.png" "$target/"
chmod +x "$target/SatPassPlanner"
cat > "$HOME/.local/share/applications/satpass-planner.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SatPass Planner
Comment=Satellite overpass schedules from TLE data
Exec="$target/SatPassPlanner"
Icon=$target/icon.png
Terminal=false
Categories=Science;Education;
EOF
echo "Installed. Look for 'SatPass Planner' in your applications menu."
