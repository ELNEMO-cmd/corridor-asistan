#!/bin/bash
# root: mount the assistant's private Python (home is noexec, so its libraries cannot be loaded from there)
mountpoint -q /run/corridor-asistan && exit 0
mkdir -p /run/corridor-asistan && mount -o loop,ro,nosuid,nodev "$(dirname "$0")/ortam.img" /run/corridor-asistan
