import os
import re
from datetime import datetime

# === CONFIGURATION ===
OLD_VERSION = "8.0.0"
NEW_VERSION = "7.0.0"
OLD_SHORT = OLD_VERSION[:3]  # e.g., "7.0"
NEW_SHORT = NEW_VERSION[:3]  # e.g., "8.0"
CURRENT_YEAR = str(datetime.now().year)

# Define the content root directory (assumes script is run from Content Root)
content_root = os.path.dirname(os.path.abspath(__file__))

# Define the file update operations
updates = [
    ("README.rst", [
        (fr"\| \*\*PowerMax for Splunk\*\*\s+\| {OLD_SHORT}\s+\|", f"| **PowerMax for Splunk**         | {NEW_SHORT}                                    |"),
        (fr"\| \*\*Technology Add-On\*\*\s+\| {OLD_VERSION}\s+\|", f"| **Technology Add-On**           | {NEW_VERSION}                                  |")
    ]),
    ("appserver/static/js/build/globalConfig.json", [
        (fr'"version":\s*"{OLD_VERSION}"', f'"version": "{NEW_VERSION}"')
    ]),
    ("default/app.conf", [
        (fr"\[id\][^\[]*?version = {OLD_VERSION}\nname = TA-DellEMC_VMAX", f"[id]\nversion = {NEW_VERSION}\nname = TA-DellEMC_VMAX"),
        (fr"\[launcher\][^\[]*?author = Philip Sheehan\nversion = {OLD_VERSION}", f"[launcher]\nauthor = Philip Sheehan\nversion = {NEW_VERSION}")
    ]),
    ("docs/source/conf.py", [
        (fr"version = u'{OLD_SHORT}'", f"version = u'{NEW_SHORT}'"),
        (fr"release = '{OLD_VERSION}.0'", f"release = '{NEW_VERSION}.0'"),
        (r"copyright = '\d{4} Dell Inc\. or its subsidiaries\.'", f"copyright = '{CURRENT_YEAR} Dell Inc. or its subsidiaries.'")
    ]),
    ("docs/source/index.rst", [
        (fr"\| \*\*PowerMax for Splunk\*\*\s+\| {OLD_VERSION}\s+\|", f"| **PowerMax for Splunk**         | {NEW_VERSION}                                                    |"),
        (fr"\| \*\*Technology Add-On\*\*\s+\| {OLD_VERSION}\s+\|", f"| **Technology Add-On**           | {NEW_VERSION}                                                    |")
    ]),
    ("docs/source/installation.rst", [
        (fr"\| \*\*PowerMax for Splunk\*\*\s+\| {OLD_VERSION}\s+\|", f"| **PowerMax for Splunk**         | {NEW_VERSION}                                  |"),
        (fr"\| \*\*Technology Add-On\*\*\s+\| {OLD_VERSION}\s+\|", f"| **Technology Add-On**           | {NEW_VERSION}                                  |")
    ])
]

# Apply updates
for rel_path, replacements in updates:
    file_path = os.path.join(content_root, rel_path)
    if os.path.exists(file_path):
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        for old, new in replacements:
            content = re.sub(old, new, content, flags=re.DOTALL)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"Updated: {rel_path}")
    else:
        print(f"File not found: {rel_path}")

# Prepend changelog entry
changelog_path = os.path.join(content_root, "ChangeLog")
changelog_entry = (
    f"PowerMax for Splunk {NEW_SHORT}  - October {CURRENT_YEAR}\n"
    f"{'=' * 44}\n"
    "- TODO:\n\n"
)

if os.path.exists(changelog_path):
    with open(changelog_path, 'r', encoding='utf-8') as f:
        existing_content = f.read()
    with open(changelog_path, 'w', encoding='utf-8') as f:
        f.write(changelog_entry + existing_content)
    print("Prepended changelog entry to ChangeLog")
else:
    with open(changelog_path, 'w', encoding='utf-8') as f:
        f.write(changelog_entry)
    print("Created ChangeLog with new entry")

print("All updates completed.")