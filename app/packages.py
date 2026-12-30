"""Prints the exact packages the .deb should contain: requirements.txt and what those need, without Brotli."""
import json
import subprocess
import sys

report = subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--dry-run', '--ignore-installed',
                         '--disable-pip-version-check', '--report', '-', '-r', 'requirements.txt'],
                        check=True, capture_output=True, text=True).stdout
for item in json.loads(report)['install']:
    if item['metadata']['name'].lower() != 'brotli':
        print(f"{item['metadata']['name']}=={item['metadata']['version']}")
