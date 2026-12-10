"""Diff parsing and chunking. Only added lines and their hunk context are sent to reviewers."""

from dataclasses import dataclass, field

CHARS_PER_TOKEN = 4  # rough heuristic; avoids a tokenizer dependency


@dataclass
class DiffChunk:
    file: str
    text: str
    added_lines: set[int] = field(default_factory=set)

    @property
    def token_estimate(self) -> int:
        return max(1, len(self.text) // CHARS_PER_TOKEN)


def split_by_file(diff: str) -> dict[str, str]:
    """Split a unified diff (as returned by GitHub) into {new_path: file_diff_text}."""
    files: dict[str, list[str]] = {}
    current: str | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = None
        elif line.startswith("+++ "):
            path = line[4:].strip()
            current = path[2:] if path.startswith("b/") else path
            if current == "/dev/null":
                current = None
        if current is not None:
            files.setdefault(current, []).append(line)
    return {path: "\n".join(lines) for path, lines in files.items()}


def _added_line_numbers(file_diff: str) -> set[int]:
    added: set[int] = set()
    new_line = 0
    for line in file_diff.splitlines():
        if line.startswith("@@"):
            # @@ -a,b +c,d @@  -> new file starts at c
            plus = line.split("+", 1)[1].split(" ", 1)[0]
            new_line = int(plus.split(",")[0])
        elif line.startswith("+") and not line.startswith("+++"):
            added.add(new_line)
            new_line += 1
        elif line.startswith(" "):
            new_line += 1
    return added


def _split_hunks(file_diff: str) -> list[str]:
    header: list[str] = []
    hunks: list[list[str]] = []
    for line in file_diff.splitlines():
        if line.startswith("@@"):
            hunks.append([line])
        elif hunks:
            hunks[-1].append(line)
        else:
            header.append(line)
    if not hunks:
        return [file_diff]
    head = "\n".join(header)
    return [head + "\n" + "\n".join(h) for h in hunks]


def chunk_diff(diff: str, token_budget: int = 6000) -> list[DiffChunk]:
    """Chunk by file. A file over budget is split on hunk boundaries. A single oversized hunk stays whole."""
    chunks: list[DiffChunk] = []
    for path, file_diff in split_by_file(diff).items():
        pieces: list[str] = []
        current = ""
        for hunk in _split_hunks(file_diff):
            candidate = f"{current}\n{hunk}" if current else hunk
            if current and len(candidate) // CHARS_PER_TOKEN > token_budget:
                pieces.append(current)
                current = hunk
            else:
                current = candidate
        if current:
            pieces.append(current)
        for piece in pieces:
            chunks.append(DiffChunk(file=path, text=piece, added_lines=_added_line_numbers(piece)))
    return chunks
