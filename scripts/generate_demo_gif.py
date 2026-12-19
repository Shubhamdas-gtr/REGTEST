"""Generate docs/assets/demo.gif (terminal demo) with Pillow.

This is a standalone maintainer tool, not a runtime dependency:
    pip install Pillow
    python scripts/generate_demo_gif.py

It renders a scripted terminal scene (type a command, print output)
frame by frame — no screen recorder required, fully reproducible.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1120, 640
MARGIN = 24
HEADER_H = 52
TEXT_X = 48
TEXT_Y = 92
LINE_H = 27
FONT_SIZE = 20

BG = (11, 15, 20)
WINDOW_BG = (17, 24, 39)
WINDOW_BORDER = (48, 54, 61)
TEXT_MAIN = (230, 237, 243)
TEXT_OUTPUT = (201, 209, 217)
TEXT_COMMENT = (139, 148, 158)
TEXT_GREEN = (63, 185, 80)
TEXT_RED = (248, 81, 73)
TEXT_YELLOW = (210, 153, 34)
CURSOR_COLOR = (230, 237, 243)

Segment = tuple[str, tuple[int, int, int]]
Line = list[Segment]


def load_font() -> ImageFont.Truetype:
    candidates = [
        Path("C:/Windows/Fonts/consola.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
    ]
    for path in candidates:
        if path.exists():
            return ImageFont.truetype(str(path), FONT_SIZE)
    return ImageFont.load_default()  # type: ignore[return-value]


class TerminalScene:
    """Accumulates terminal lines and snapshots animation frames."""

    def __init__(self, font: ImageFont.Truetype) -> None:
        self.font = font
        self.lines: list[Line] = []
        self.frames: list[tuple[Image.Image, int]] = []

    def _visible_lines(self) -> list[Line]:
        max_lines = (HEIGHT - TEXT_Y - 20) // LINE_H
        return self.lines[-max_lines:]

    def _render(self) -> Image.Image:
        img = Image.new("RGB", (WIDTH, HEIGHT), BG)
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(
            [MARGIN, MARGIN, WIDTH - MARGIN, HEIGHT - MARGIN],
            radius=18,
            fill=WINDOW_BG,
            outline=WINDOW_BORDER,
            width=2,
        )
        # Window controls + title
        for i, color in enumerate([(248, 81, 73), (210, 153, 34), (63, 185, 80)]):
            cx = MARGIN + 28 + i * 26
            cy = MARGIN + HEADER_H // 2
            draw.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=color)
        draw.text(
            (MARGIN + 110, MARGIN + 14),
            "REGTEST — terminal demo",
            fill=TEXT_COMMENT,
            font=self.font,
        )
        draw.line(
            [MARGIN + 14, MARGIN + HEADER_H, WIDTH - MARGIN - 14, MARGIN + HEADER_H],
            fill=WINDOW_BORDER,
            width=1,
        )

        visible = self._visible_lines()
        cursor_x = TEXT_X
        for row, line in enumerate(visible):
            y = TEXT_Y + row * LINE_H
            x = TEXT_X
            is_last = row == len(visible) - 1
            for text, color in line:
                draw.text((x, y), text, fill=color, font=self.font)
                x += int(self.font.getlength(text))
            if is_last:
                cursor_x = x + 4
        if visible:
            last_y = TEXT_Y + (len(visible) - 1) * LINE_H
            draw.rectangle(
                [cursor_x, last_y + 3, cursor_x + 10, last_y + FONT_SIZE + 3],
                fill=CURSOR_COLOR,
            )
        return img

    def snapshot(self, duration_ms: int) -> None:
        frame = self._render()
        if self.frames and frame.tobytes() == self.frames[-1][0].tobytes():
            image, total = self.frames[-1]
            self.frames[-1] = (image, total + duration_ms)
        else:
            self.frames.append((frame, duration_ms))

    def type_command(self, command: str, *, step: int = 2, step_ms: int = 35) -> None:
        line: Line = [("$ ", TEXT_GREEN), ("", TEXT_MAIN)]
        self.lines.append(line)
        for end in range(1, len(command) + 1, step):
            line[1] = (command[:end], TEXT_MAIN)
            self.snapshot(step_ms)
        line[1] = (command, TEXT_MAIN)
        self.snapshot(step_ms)

    def print_line(
        self, text: str, *, color: tuple[int, int, int] = TEXT_OUTPUT
    ) -> None:
        if "regressed" in text and "|" in text:
            color = TEXT_RED
        elif text.startswith("Warning:"):
            color = TEXT_YELLOW
        self.lines.append([(text, color)])
        self.snapshot(240)

    def print_block(self, text: str) -> None:
        for line in text.strip("\n").splitlines():
            self.print_line(line)

    def comment(self, text: str) -> None:
        self.lines.append([(text, TEXT_COMMENT)])
        self.snapshot(500)

    def pause(self, duration_ms: int) -> None:
        if self.frames:
            image, total = self.frames[-1]
            self.frames[-1] = (image, total + duration_ms)
        else:
            self.snapshot(duration_ms)


def build_scene(font: ImageFont.Truetype) -> list[tuple[Image.Image, int]]:
    scene = TerminalScene(font)
    scene.snapshot(900)  # blank terminal beat before the first command

    scene.type_command("regtest run suite.yaml --save-baseline")
    scene.print_block(
        """
     summarizer (mock/echo)
+-----------------------------------+
| Test           | Status | Details |
|----------------+--------+---------|
| short-sentence | PASS   | -       |
| mentions-input | PASS   | -       |
+-----------------------------------+

Summary: 2/2 passed, 0 failed
Saved run 1 to .regtest/regtest.db as baseline.
"""
    )
    scene.pause(700)

    scene.comment("# now break it: cat -> dog")
    scene.type_command("regtest compare suite.yaml --against main")
    scene.print_block(
        """
Warning: prompt has changed since baseline (main).

       summarizer vs baseline main
+-------------------------------------------------+
| Test           | Baseline | Current | Status    |
|----------------+----------+---------+-----------|
| short-sentence | PASS     | FAIL    | regressed |
| mentions-input | PASS     | PASS    | unchanged |
+-------------------------------------------------+

Summary: 1 regressed, 0 improved, 0 changed, 1 unchanged, 0 added, 0 removed
"""
    )
    scene.pause(1800)
    return scene.frames


def main() -> None:
    font = load_font()
    frames = build_scene(font)
    output = Path(__file__).resolve().parent.parent / "docs" / "assets" / "demo.gif"
    output.parent.mkdir(parents=True, exist_ok=True)
    images = [frame for frame, _ in frames]
    durations = [duration for _, duration in frames]
    images[0].save(
        output,
        save_all=True,
        append_images=images[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    total_ms = sum(durations)
    print(
        f"wrote {output} ({output.stat().st_size} bytes, {len(images)} frames, {total_ms / 1000:.1f}s)"
    )


if __name__ == "__main__":
    main()
