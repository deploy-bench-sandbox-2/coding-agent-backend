import json
import re

HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def clean_path(raw):
    path = raw.rstrip("\r\n").split("\t")[0].strip()
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


def apply_hunks(source, lines, index):
    result = []
    position = 0
    while index < len(lines) and lines[index].startswith("@@"):
        match = HUNK.match(lines[index])
        if match is None:
            raise ValueError(f"bad hunk header: {lines[index]!r}")
        old_start, old_left = int(match.group(1)), int(match.group(2) or 1)
        new_left = int(match.group(4) or 1)
        start = old_start - 1 if old_left else old_start
        if start < position:
            raise ValueError("hunks overlap or are out of order")
        result.extend(source[position:start])
        position = start
        index += 1
        while old_left or new_left:
            if index >= len(lines):
                raise ValueError("patch ends inside a hunk")
            line = lines[index]
            tag, text = (" ", "\n") if line in ("\n", "\r\n") else (line[:1], line[1:])
            if tag in (" ", "-"):
                if position >= len(source) or source[position].rstrip("\r\n") != text.rstrip("\r\n"):
                    raise ValueError(f"hunk does not match the file at line {position + 1}")
                if tag == " ":
                    result.append(source[position])
                    new_left -= 1
                position += 1
                old_left -= 1
            elif tag == "+":
                result.append(text)
                new_left -= 1
            else:
                raise ValueError(f"unexpected line in hunk: {line!r}")
            index += 1
            if index < len(lines) and lines[index].startswith("\\"):
                if tag == "+":
                    result[-1] = result[-1].rstrip("\r\n")
                index += 1
    result.extend(source[position:])
    return result, index


def main(data):
    files = dict(data["files"])
    lines = data["patch"].splitlines(keepends=True)
    changed = []
    index = 0
    while index < len(lines):
        if lines[index].startswith("--- ") and index + 1 < len(lines) and lines[index + 1].startswith("+++ "):
            old_path = clean_path(lines[index][4:])
            new_path = clean_path(lines[index + 1][4:])
            if old_path is not None and old_path not in files:
                raise ValueError(f"patch changes a file that does not exist: {old_path}")
            source = files.pop(old_path).splitlines(keepends=True) if old_path is not None else []
            result, index = apply_hunks(source, lines, index + 2)
            if new_path is not None:
                files[new_path] = "".join(result)
            changed.append(new_path or old_path)
        else:
            index += 1
    print("FILES " + json.dumps({"files": files, "changed": changed}))
