# replace — an exact replacement in a file

Instead of a one-off script for every edit: several blocks at once, all or none.

```bash
python3 "$UML_HUB/tools/replace/replace.py" src/a.py <<'EOF'
<<<<<<< OLD
the text as it is in the file
=======
the new text
>>>>>>> NEW
EOF
```

Whole lines are compared; a file with Windows line ends keeps them. Every old text must be in the file exactly once, with `--times N` exactly N times. Zero or two, an empty old text, a broken block — code 1, the lines where it was found, and the file is not changed. The new text is empty — the old one is deleted. The file is replaced whole, its rights stay.

The guards see the file it writes like the one of `sed -i`. Tests: `python3 -B -m unittest discover tools/replace`.
