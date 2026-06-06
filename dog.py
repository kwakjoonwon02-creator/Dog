#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🐕 화려한 강아지 터미널 애니메이션 🐕
=======================================
터미널에서 강아지가 뛰어다니는 화려한 ASCII 아트 애니메이션입니다.
표준 라이브러리만 사용하므로 별도 설치 없이 바로 실행됩니다.

실행:  python3 dog.py
종료:  Ctrl + C
"""

import math
import os
import random
import shutil
import sys
import time

# ---------------------------------------------------------------------------
# ANSI 색상/스타일 코드
# ---------------------------------------------------------------------------
RESET = "\033[0m"
BOLD = "\033[1m"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"
CLEAR = "\033[2J\033[H"


def rgb(r, g, b):
    """24비트 트루컬러 전경색 코드."""
    return f"\033[38;2;{r};{g};{b}m"


def rgb_bg(r, g, b):
    """24비트 트루컬러 배경색 코드."""
    return f"\033[48;2;{r};{g};{b}m"


def rainbow(t):
    """시간값 t에 따라 무지개색 RGB 튜플을 반환."""
    r = int(math.sin(t + 0) * 127 + 128)
    g = int(math.sin(t + 2.094) * 127 + 128)
    b = int(math.sin(t + 4.188) * 127 + 128)
    return r, g, b


# ---------------------------------------------------------------------------
# 강아지 애니메이션 프레임 (뛰는 모습 2종)
# ---------------------------------------------------------------------------
DOG_FRAMES = [
    [
        r"    __      _    ",
        r"  o'')}____//   ",
        r"   `_/      )    ",
        r"   (_(_/-(_/     ",
    ],
    [
        r"    __      _    ",
        r"  o'')}____//   ",
        r"   `_/      )    ",
        r"   (_/'-'\_/     ",
    ],
]

# 앉아서 짖는 강아지 (등장 인사용)
DOG_BARK = [
    r"     __        ",
    r"  o'')}____    ",
    r"   `_/      )  ",
    r"   (_(_/-(_/   ",
]

PAW = "🐾"
HEARTS = ["♥", "❤", "♡"]
SPARKLES = ["✦", "✧", "✺", "⋆", "*", "·", "•"]
BARKS = ["멍!", "왈왈!", "우우~", "컹컹!", "멍멍!", "낑낑~"]


def term_size():
    size = shutil.get_terminal_size(fallback=(80, 24))
    return max(40, size.columns), max(16, size.lines)


def colorize_dog(frame_lines, body_color):
    """강아지 라인에 색을 입히고 눈(o)을 강조한다."""
    out = []
    eye = rgb(255, 80, 80) + BOLD
    for line in frame_lines:
        colored = ""
        for ch in line:
            if ch == "o":
                colored += eye + ch + RESET + body_color
            else:
                colored += ch
        out.append(body_color + BOLD + colored + RESET)
    return out


class Sparkle:
    """배경에서 반짝이는 별 입자."""

    def __init__(self, width, height):
        self.x = random.randint(0, width - 1)
        self.y = random.randint(0, height - 1)
        self.char = random.choice(SPARKLES)
        self.life = random.uniform(0.4, 1.0)
        self.phase = random.uniform(0, math.pi * 2)


class FloatingText:
    """위로 떠오르며 사라지는 텍스트(멍!, 하트 등)."""

    def __init__(self, x, y, text, color):
        self.x = x
        self.y = float(y)
        self.text = text
        self.color = color
        self.life = 1.0


class Scene:
    def __init__(self):
        self.width, self.height = term_size()
        self.grid = {}
        self.sparkles = [Sparkle(self.width, self.height)
                         for _ in range(max(10, self.width // 4))]
        self.floats = []
        self.paw_trail = []  # (x, y, age)
        self.frame_count = 0

    # --- 버퍼 그리기 헬퍼 --------------------------------------------------
    def reset_buffer(self):
        self.buffer = [[" "] * self.width for _ in range(self.height)]
        self.color_buffer = [[""] * self.width for _ in range(self.height)]

    def put(self, x, y, ch, color=""):
        if 0 <= y < self.height and 0 <= x < self.width:
            self.buffer[y][x] = ch
            self.color_buffer[y][x] = color

    def put_str(self, x, y, s, color=""):
        for i, ch in enumerate(s):
            self.put(x + i, y, ch, color)

    # --- 각 요소 렌더 ------------------------------------------------------
    def draw_border(self, t):
        r, g, b = rainbow(t)
        c = rgb(r, g, b) + BOLD
        top = "╔" + "═" * (self.width - 2) + "╗"
        bot = "╚" + "═" * (self.width - 2) + "╝"
        self.put_str(0, 0, top, c)
        self.put_str(0, self.height - 1, bot, c)
        for y in range(1, self.height - 1):
            r, g, b = rainbow(t + y * 0.2)
            c = rgb(r, g, b) + BOLD
            self.put(0, y, "║", c)
            self.put(self.width - 1, y, "║", c)

    def draw_title(self, t):
        title = "  ✨ 멍멍이의 화려한 산책 ✨  "
        x = (self.width - len(title)) // 2
        for i, ch in enumerate(title):
            r, g, b = rainbow(t * 2 + i * 0.3)
            self.put(x + i, 1, ch, rgb(r, g, b) + BOLD)

    def draw_ground(self, t):
        gy = self.height - 3
        for x in range(1, self.width - 1):
            shade = 60 + int(20 * math.sin(x * 0.3 + t))
            self.put(x, gy + 1, "▔", rgb(80 + shade, 50 + shade // 2, 30))
        # 잔디
        for x in range(1, self.width - 1, 2):
            if random.random() < 0.5:
                g = 120 + random.randint(0, 100)
                self.put(x, gy, random.choice(",.'`"), rgb(30, g, 40))

    def update_sparkles(self, t):
        for s in self.sparkles:
            twinkle = (math.sin(t * 3 + s.phase) + 1) / 2
            if twinkle > 0.3:
                bright = int(120 + twinkle * 135)
                r, g, b = rainbow(t + s.phase)
                col = rgb((r + bright) // 2, (g + bright) // 2, (b + bright) // 2)
                self.put(s.x, s.y, s.char, col)
            # 가끔 위치 변경
            if random.random() < 0.01:
                s.x = random.randint(1, self.width - 2)
                s.y = random.randint(2, self.height - 4)
                s.char = random.choice(SPARKLES)

    def draw_paw_trail(self):
        new_trail = []
        for (x, y, age) in self.paw_trail:
            if age < 12:
                fade = 1 - age / 12
                c = int(200 * fade)
                self.put(x, y, PAW if age < 6 else "·", rgb(c, c // 2, 30))
                new_trail.append((x, y, age + 1))
        self.paw_trail = new_trail

    def update_floats(self):
        alive = []
        for f in self.floats:
            f.y -= 0.4
            f.life -= 0.04
            if f.life > 0:
                fade = int(255 * f.life)
                self.put_str(int(f.x), int(f.y), f.text, f.color)
                alive.append(f)
        self.floats = alive

    def draw_dog(self, dog_x, dog_y, t, facing):
        frame = DOG_FRAMES[self.frame_count // 4 % len(DOG_FRAMES)]
        # 몸 색깔을 부드럽게 변화
        r, g, b = rainbow(t * 0.5)
        body = rgb(min(255, r + 60), min(255, g + 40), 60)
        colored = colorize_dog(frame, body)

        for dy, line in enumerate(frame):
            if facing < 0:
                line = mirror(line)
            sx = dog_x
            # 색 적용을 위해 문자 단위로 출력
            eye_col = rgb(255, 90, 90) + BOLD
            for dx, ch in enumerate(line):
                if ch == " ":
                    continue
                col = eye_col if ch == "o" else body + BOLD
                self.put(sx + dx, dog_y + dy, ch, col)

    # --- 메인 루프 ---------------------------------------------------------
    def render(self):
        sys.stdout.write("\033[H")  # 커서 홈
        out = []
        prev_color = None
        for y in range(self.height):
            row = []
            prev_color = None
            for x in range(self.width):
                col = self.color_buffer[y][x]
                ch = self.buffer[y][x]
                if col != prev_color:
                    row.append(RESET)
                    if col:
                        row.append(col)
                    prev_color = col
                row.append(ch)
            row.append(RESET)
            out.append("".join(row))
        sys.stdout.write("\n".join(out))
        sys.stdout.flush()


def mirror(line):
    swap = {"(": ")", ")": "(", "/": "\\", "\\": "/",
            "'": "`", "`": "'", "{": "}", "}": "{", "<": ">", ">": "<"}
    return "".join(swap.get(c, c) for c in reversed(line))


def main():
    scene = Scene()
    sys.stdout.write(HIDE_CURSOR + CLEAR)

    dog_w = max(len(l) for l in DOG_FRAMES[0])
    dog_x = 2.0
    direction = 1
    speed = 0.9
    t0 = time.time()

    try:
        while True:
            # 터미널 크기 변동 대응
            w, h = term_size()
            if (w, h) != (scene.width, scene.height):
                scene = Scene()

            t = time.time() - t0
            scene.reset_buffer()
            scene.frame_count += 1

            ground_y = scene.height - 3
            # 강아지 위아래 통통 튀는 점프 효과
            bounce = abs(math.sin(t * 6)) * 1.5
            dog_y = int(ground_y - len(DOG_FRAMES[0]) - bounce)

            # 배경 → 앞쪽 순서로 그리기
            scene.draw_border(t)
            scene.update_sparkles(t)
            scene.draw_title(t)
            scene.draw_ground(t)
            scene.draw_paw_trail()
            scene.update_floats()
            scene.draw_dog(int(dog_x), dog_y, t, direction)

            # 발자국 남기기
            if scene.frame_count % 5 == 0:
                foot_x = int(dog_x) + (1 if direction > 0 else dog_w - 2)
                scene.paw_trail.append((foot_x, ground_y, 0))

            # 가끔 멍! 짖기 + 하트 뿜기
            if random.random() < 0.04:
                bark = random.choice(BARKS)
                bx = int(dog_x) + (dog_w if direction > 0 else -len(bark))
                r, g, b = rainbow(t * 3)
                scene.floats.append(
                    FloatingText(bx, dog_y - 1, bark, rgb(255, 230, 120) + BOLD))
            if random.random() < 0.06:
                hx = int(dog_x) + dog_w // 2 + random.randint(-2, 2)
                scene.floats.append(
                    FloatingText(hx, dog_y, random.choice(HEARTS),
                                 rgb(255, 80, 120) + BOLD))

            # 이동 및 벽 반사
            dog_x += speed * direction
            if dog_x < 2:
                dog_x = 2
                direction = 1
            elif dog_x > scene.width - dog_w - 2:
                dog_x = scene.width - dog_w - 2
                direction = -1

            scene.render()
            time.sleep(0.06)

    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(SHOW_CURSOR + RESET + "\n")
        # 작별 인사
        bye_color = rgb(255, 180, 80) + BOLD
        print(bye_color + "  멍멍! 또 놀러와요! 🐕💛" + RESET)


if __name__ == "__main__":
    main()
