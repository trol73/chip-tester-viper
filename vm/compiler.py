#!/usr/bin/env python3
"""
compiler.py — ассемблер для ВМ (ISA v1.5).
Использование:
    python3 compiler.py input.asm -o output.bin [-l output.lst]

Изменения v1.5:
  - RJMPF/RJMPB (замена RJMP/RCALL): PC += n8 / PC -= n8 (0..255).
  - Имена портов (PORT_NAMES) — распознаются в выражениях.
  - Имена SYSCALL (SYSCALL_NAMES) — распознаются в выражениях.
  - SUB R0,R0 / OR R0,R0 / CMP R0,R0 / FCH — ошибка (RESERVED).
  - ROL R0 / LSL R0 — псевдонимы ADC R0,R0 / ADD R0,R0.
  - NOP — псевдоним MOV R0,R0 (0x00).
  - SBC R0,R0 — разрешён (branchless).
"""

import sys
import re
import argparse
from dataclasses import dataclass, field
from typing import Optional

# ============================================================
# 1. Таблица опкодов
# ============================================================

INSTR = {
    # MOV (особый случай: Rd==Rs, n!=0 — ошибка; n==0 — NOP)
    "MOV":  (0x00, 1, 'rd_rs'),
    # АЛУ
    "ADD":  (0x40, 1, 'rd_r0'),
    "ADC":  (0x44, 1, 'rd_r0'),
    "SUB":  (0x48, 1, 'rd_r0'),
    "SBC":  (0x4C, 1, 'rd_r0'),
    "AND":  (0x50, 1, 'rd_r0'),
    "OR":   (0x54, 1, 'rd_r0'),
    "XOR":  (0x58, 1, 'rd_r0'),
    "CMP":  (0x5C, 1, 'rd_r0'),
    # Immediate-АЛУ (только R0) — v1.6
    "SUBI": (0x48, 2, 'r0_v8'),
    "ORI":  (0x54, 2, 'r0_v8'),
    "CMPI": (0x5C, 2, 'r0_v8'),
    "ADDI": (0xC1, 2, 'r0_v8'),
    "ADCI": (0xD2, 2, 'r0_v8'),
    "XORI": (0xC4, 2, 'r0_v8'),
    "SBCI": (0xC7, 2, 'r0_v8'),
    "ANDI": (0xD1, 2, 'r0_v8'),    
    # Одноместные
    "INC":  (0x60, 1, 'rd'),
    "DEC":  (0x68, 1, 'rd'),
    "PUSH": (0x70, 1, 'rd'),
    "POP":  (0x78, 1, 'rd'),
    # Память/порты
    "MOVI":   (0x80, 2, 'rd_v8'),
    "LOADI":  (0x88, 2, 'rd_v8'),
    "STOREI": (0x90, 2, 'rd_v8'),
    "LOAD":   (0x98, 1, 'rd'),
    "STORE":  (0xA0, 1, 'rd'),
    "NOT":    (0xA8, 1, 'rd'),
    "IN":     (0xB0, 2, 'rd_port8'),
    "OUT":    (0xB8, 2, 'port8_rs'),  # OUT port8, Rs (если второй — регистр)
    # Сдвиги/служебные
    "ROR":  (0xC2, 1, 'r0'),
    "NOP":  (0xC3, 1, 'none'),        # псевдоним MOV R0,R0 (0x00) — см. _encode
    "LSR":  (0xC5, 1, 'r0'),
    "RET":  (0xC6, 1, 'none'),
    # Переходы
    "IJMP":  (0xC8, 1, 'none'),
    "ICALL": (0xC9, 1, 'none'),
    "JMP":   (0xCA, 3, 'v16'),
    "CALL":  (0xCB, 3, 'v16'),
    "RJMPF": (0xCC, 2, 'v8'),        # PC += n8 (0..255)
    "RJMPB": (0xCD, 2, 'v8'),        # PC -= n8 (0..255)
    "JPC":   (0xCE, 4, 'p8_v16'),
    "JPS":   (0xCF, 4, 'p8_v16'),
    # SYSCALL
    "SYSCALL": (0xD0, 2, 'v8'),
    # Условные переходы (VS/VC вместо PO/PE)
    "JNZ":  (0xD8, 3, 'ccc_v16'),
    "JZ":   (0xD9, 3, 'ccc_v16'),
    "JNC":  (0xDA, 3, 'ccc_v16'),
    "JC":   (0xDB, 3, 'ccc_v16'),
    "JVS":  (0xDC, 3, 'ccc_v16'),
    "JVC":  (0xDD, 3, 'ccc_v16'),
    "JP":   (0xDE, 3, 'ccc_v16'),
    "JM":   (0xDF, 3, 'ccc_v16'),
    # Условные вызовы (VS/VC вместо PO/PE)
    "CALLNZ": (0xE0, 3, 'ccc_v16'),
    "CALLZ":  (0xE1, 3, 'ccc_v16'),
    "CALLNC": (0xE2, 3, 'ccc_v16'),
    "CALLC":  (0xE3, 3, 'ccc_v16'),
    "CALLVS": (0xE4, 3, 'ccc_v16'),
    "CALLVC": (0xE5, 3, 'ccc_v16'),
    "CALLP":  (0xE6, 3, 'ccc_v16'),
    "CALLM":  (0xE7, 3, 'ccc_v16'),
    # Пары/служебные
    "INCX":  (0xE8, 1, 'none'),
    "DECX":  (0xE9, 1, 'none'),
    "INCY":  (0xEA, 1, 'none'),
    "DECY":  (0xEB, 1, 'none'),
    "INCZ":  (0xEC, 1, 'none'),
    "DECZ":  (0xED, 1, 'none'),
    "HALT":  (0xEE, 1, 'none'),
    "BREAK": (0xEF, 1, 'none'),
    "SEC":   (0xF0, 1, 'none'),
    "CLC":   (0xF1, 1, 'none'),
    "LPC":   (0xF2, 1, 'none'),
    "CPB":   (0xF3, 1, 'none')
    # Псевдонимы для пар
    "INC X": (0xE8, 1, 'none'),
    "DEC X": (0xE9, 1, 'none'),
    "INC Y": (0xEA, 1, 'none'),
    "DEC Y": (0xEB, 1, 'none'),
    "INC Z": (0xEC, 1, 'none'),
    "DEC Z": (0xED, 1, 'none'),
}

OUT_CONST_OPCODE = 0xC0

# ============================================================
# 2. Имена портов и SYSCALL (v1.5)
# ============================================================

PORT_NAMES = {
    "FLAGS": 0x00,
    "PC_LO": 0x01,
    "PC_HI": 0x02,
    "SP_LO": 0x03,
    "SP_HI": 0x04,
    "ZIF_SET_PIN": 0x05,
    "ZIF_CLEAR_PIN": 0x06,
    "ZIF_TOGGLE_PIN": 0x07,
    "ZIF_SET_DDR": 0x08,
    "ZIF_CLEAR_DDR": 0x09,
    "ZIF_POWER_PLUS": 0x0A,
    "ZIF_POWER_MINUS": 0x0B,
    "BUS0": 0x0C,
    "BUS1": 0x0D,
    "BUS2": 0x0E,
    "BUS3": 0x0F,
    "UART_DATA": 0x10,
    "KEYBOARD": 0x11,
}

SYSCALL_NAMES = {
    "SC_UART_READ": 0x00,
    "SC_UART_TRY_READ": 0x01,
    "SC_UART_WRITE": 0x02,
    "SC_SET_COLOR": 0x03,
    "SC_SET_BACKGROUND": 0x04,
    "SC_DRAW_RECT": 0x05,
    "SC_FILL_RECT": 0x06,
    "SC_DRAW_CIRCLE": 0x07,
    "SC_FILL_CIRCLE": 0x08,
    "SC_DRAW_CHAR": 0x09,
    "SC_FILL_CHAR": 0x0A,
    "SC_DRAW_STR": 0x0B,
    "SC_FILL_STR": 0x0C,
    "SC_KEY_READ": 0x0D,
    "SC_KEY_WAIT": 0x0E,
}

KEY_NAMES = {
    "KEY_UP": 0x01,
    "KEY_DOWN": 0x02,
    "KEY_LEFT": 0x04,
    "KEY_RIGHT": 0x08,
    "KEY_ENTER": 0x10,
}

# Объединяем все именованные константы (для parse_expr)
CONST_NAMES = {}
CONST_NAMES.update(PORT_NAMES)
CONST_NAMES.update(SYSCALL_NAMES)
CONST_NAMES.update(KEY_NAMES)

# ============================================================
# 3. Ошибки
# ============================================================

class ExprError(Exception):
    pass

# ============================================================
# 4. Выражения
# ============================================================

def tokenize_expr(s: str):
    token_re = re.compile(r"""
        (?P<space>\s+)
      | (?P<num>0[xX][0-9a-fA-F]+|0[bB][01]+|\d+)
      | (?P<char>'(?:\\.|[^'\\])')
      | (?P<lowhigh>LOW|HIGH)
      | (?P<label>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<op>[+\-*/()])
    """, re.VERBOSE | re.IGNORECASE)	
#    token_re = re.compile(r"""
#        (?P<space>\s+)
#      | (?P<num>0[xX][0-9a-fA-F]+|0[bB][01]+|\d+)
#      | (?P<char>'(?:\\.|[^'\\])')
#      | (?P<label>[A-Za-z_][A-Za-z0-9_]*)
#      | (?P<lowhigh>LOW|HIGH)
#      | (?P<op>[+\-*/()])
#    """, re.VERBOSE | re.IGNORECASE)
    tokens = []
    pos = 0
    while pos < len(s):
        m = token_re.match(s, pos)
        if not m:
            raise ExprError(f"bad token at {pos}: {s[pos:pos+10]!r}")
        pos = m.end()
        if m.group('space'):
            continue
        if m.group('num'):
            tokens.append(('num', m.group('num')))
        elif m.group('char'):
            ch = m.group('char')[1:-1]
            if ch.startswith('\\'):
                esc = {'n':10, 'r':13, 't':9, '0':0, '\\':92, "'":39, '"':34}
                ch = esc.get(ch[1], ord(ch[1]))
                tokens.append(('num', str(ch)))
            else:
                tokens.append(('num', str(ord(ch))))
        elif m.group('label'):
            tokens.append(('label', m.group('label')))
        elif m.group('lowhigh'):
            tokens.append(('lowhigh', m.group('lowhigh').upper()))
        elif m.group('op'):
            tokens.append(('op', m.group('op')))
    return tokens

class ExprParser:
    def __init__(self, tokens, symbols, cur_addr):
        self.tokens = tokens
        self.pos = 0
        self.symbols = symbols
        self.cur_addr = cur_addr

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else (None, None)

    def next(self):
        t = self.peek()
        self.pos += 1
        return t

    def parse(self):
        v = self.expr()
        if self.pos != len(self.tokens):
            raise ExprError(f"trailing tokens: {self.tokens[self.pos:]}")
        return v

    def expr(self):
        v = self.term()
        while self.peek()[0] == 'op' and self.peek()[1] in '+-':
            op = self.next()[1]
            r = self.term()
            v = v + r if op == '+' else v - r
        return v

    def term(self):
        v = self.factor()
        while self.peek()[0] == 'op' and self.peek()[1] in '*/':
            op = self.next()[1]
            r = self.factor()
            if op == '*':
                v = v * r
            else:
                if r == 0:
                    raise ExprError("division by zero")
                v = v // r
        return v

    def factor(self):
        t, v = self.next()
        if t == 'num':
            vl = v.lower()
            if vl.startswith('0x'):
                return int(v, 16)
            if vl.startswith('0b'):
                return int(v, 2)
            return int(v)
        if t == 'label':
            # Сначала ищем в CONST_NAMES (порты, SYSCALL, клавиши)
            if v in CONST_NAMES:
                return CONST_NAMES[v]
            if v in self.symbols:
                return self.symbols[v]
            raise ExprError(f"undefined symbol: {v}")
        if t == 'op' and v == '(':
            r = self.expr()
            t2, v2 = self.next()
            if t2 != 'op' or v2 != ')':
                raise ExprError("expected ')'")
            return r
        if t == 'op' and v == '-':
            return -self.factor()
        if t == 'op' and v == '+':
            return self.factor()
        if t == 'lowhigh':
            t2, v2 = self.next()
            if t2 != 'op' or v2 != '(':
                raise ExprError("expected '(' after LOW/HIGH")
            r = self.expr()
            t3, v3 = self.next()
            if t3 != 'op' or v3 != ')':
                raise ExprError("expected ')'")
            return r & 0xFF if v == 'LOW' else (r >> 8) & 0xFF
        raise ExprError(f"unexpected token: {t} {v}")

def parse_expr(s: str, symbols: dict, cur_addr: int) -> int:
    tokens = tokenize_expr(s.strip())
    return ExprParser(tokens, symbols, cur_addr).parse()

# ============================================================
# 5. Разбор строки
# ============================================================

@dataclass
class Line:
    lineno: int
    label: Optional[str]
    mnemonic: Optional[str]
    operands: list
    raw: str

def strip_comment(s: str) -> str:
    out = []
    in_str = False
    in_char = False
    i = 0
    while i < len(s):
        c = s[i]
        if in_str:
            out.append(c)
            if c == '"' and (i == 0 or s[i-1] != '\\'):
                in_str = False
        elif in_char:
            out.append(c)
            if c == "'" and (i == 0 or s[i-1] != '\\'):
                in_char = False
        else:
            if c == ';':
                break
            if c == '"':
                in_str = True
            elif c == "'":
                in_char = True
            out.append(c)
        i += 1
    return ''.join(out).rstrip()

def split_operands(s: str) -> list:
    out = []
    depth = 0
    cur = []
    in_str = False
    in_char = False
    i = 0
    while i < len(s):
        c = s[i]
        if in_str:
            cur.append(c)
            if c == '"' and (i == 0 or s[i-1] != '\\'):
                in_str = False
        elif in_char:
            cur.append(c)
            if c == "'" and (i == 0 or s[i-1] != '\\'):
                in_char = False
        else:
            if c == '"':
                in_str = True
                cur.append(c)
            elif c == "'":
                in_char = True
                cur.append(c)
            elif c == '(':
                depth += 1
                cur.append(c)
            elif c == ')':
                depth -= 1
                cur.append(c)
            elif c == ',' and depth == 0:
                out.append(''.join(cur).strip())
                cur = []
            else:
                cur.append(c)
        i += 1
    if cur:
        out.append(''.join(cur).strip())
    return out

def parse_line(line: str, lineno: int) -> Optional[Line]:
    raw = line
    s = strip_comment(line).strip()
    if not s:
        return None
    label = None
    m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$', s)
    if m:
        label = m.group(1)
        s = m.group(2).strip()
        if not s:
            return Line(lineno, label, None, [], raw)
    m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$', s)
    if m:
        return Line(lineno, label, '.EQU', [m.group(1), m.group(2).strip()], raw)
    m = re.match(r'^(\.[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*)\s*(.*)$', s)
    if not m:
        raise ExprError(f"line {lineno}: bad syntax: {s!r}")
    mnemonic = m.group(1).upper()
    rest = m.group(2).strip()
    m2 = re.match(r'^(INC|DEC)\s+([XYZ])\s*(.*)$', rest, re.IGNORECASE)
    if mnemonic in ('INC', 'DEC') and m2:
        mnemonic = f"{m.group(1).upper()} {m2.group(2).upper()}"
        rest = m2.group(3).strip()
    operands = split_operands(rest) if rest else []
    return Line(lineno, label, mnemonic, operands, raw)

# ============================================================
# 6. Регистры
# ============================================================

def parse_reg(s: str, allowed: range) -> int:
    m = re.match(r'^[Rr]([0-7])$', s.strip())
    if not m:
        raise ExprError(f"bad register: {s!r}")
    n = int(m.group(1))
    if n not in allowed:
        raise ExprError(f"register R{n} not allowed here (allowed: {list(allowed)})")
    return n

# ============================================================
# 7. Ассемблер
# ============================================================

class Assembler:
    def __init__(self):
        self.symbols = {}
        self.lines = []
        self.bin = bytearray()
        self.listing = []
        self.addr = 0

    def parse_file(self, path):
        with open(path, 'r', encoding='utf-8') as f:
            for i, line in enumerate(f, 1):
                ln = parse_line(line, i)
                if ln is not None:
                    self.lines.append(ln)

    def pass1(self):
        addr = 0
        for ln in self.lines:
            if ln.mnemonic == '.EQU':
                if ln.label:
                    raise ExprError(f"line {ln.lineno}: label before = not supported")
                # .equ name expr (через пробел) ИЛИ name = expr (два операнда)
                if len(ln.operands) == 2:
                    name, expr = ln.operands
                elif len(ln.operands) == 1:
                    parts = ln.operands[0].split(None, 1)
                    if len(parts) != 2:
                        raise ExprError(f"line {ln.lineno}: .EQU needs 2 operands (name, expr): {ln.operands}")
                    name, expr = parts
                else:
                    raise ExprError(f"line {ln.lineno}: .EQU needs 2 operands (name, expr), got {len(ln.operands)}: {ln.operands}")
                name = name.strip()
                expr = expr.strip()
#
#            if ln.mnemonic == '.EQU':
#                if ln.label:
#                    raise ExprError(f"line {ln.lineno}: label before = not supported")
#                if len(ln.operands) != 2:
#                    raise ExprError(f"line {ln.lineno}: .EQU needs 2 operands (name, expr), got {len(ln.operands)}: {ln.operands}")
#                name, expr = ln.operands
                if name in self.symbols:
                    raise ExprError(f"line {ln.lineno}: duplicate symbol {name}")
                try:
                    v = parse_expr(expr, self.symbols, addr)
                except ExprError as e:
                    raise ExprError(f"line {ln.lineno}: {e}")
                self.symbols[name] = v
                continue
            if ln.label:
                if ln.label in self.symbols:
                    raise ExprError(f"line {ln.lineno}: duplicate label {ln.label}")
                self.symbols[ln.label] = addr
            if ln.mnemonic is None:
                continue
            mn = ln.mnemonic
            if mn.startswith('.'):
                addr = self._dir_pass1(ln, addr)
            else:
                # Псевдонимы (не в INSTR) — пропускаем проверку
                if mn in ('ROL', 'LSL'):
                    addr += 1  # псевдонимы (1 байт)
                    continue
                if mn == 'FCH':
                    addr += 1  # RESERVED (1 байт) — ошибка на pass2
                    continue
                if mn not in INSTR:
                    raise ExprError(f"line {ln.lineno}: unknown mnemonic {mn}")
                base, length, fmt = INSTR[mn]
                if fmt == 'port8_v8':
                    length = 3
                addr += length
        self.symbols['__end__'] = addr

    def _dir_pass1(self, ln: Line, addr: int) -> int:
        d = ln.mnemonic.lower()
        if d == '.org':
            if len(ln.operands) != 1:
                raise ExprError(f"line {ln.lineno}: .org needs 1 operand")
            new_addr = parse_expr(ln.operands[0], self.symbols, addr)
            if new_addr < addr:
                raise ExprError(f"line {ln.lineno}: .org back not supported")
            return new_addr
        if d == '.byte':
            return addr + len(ln.operands)
        if d == '.word':
            return addr + 2 * len(ln.operands)
        if d == '.asciz':
            if len(ln.operands) != 1:
                raise ExprError(f"line {ln.lineno}: .asciz needs 1 operand")
            s = ln.operands[0]
            if not (s.startswith('"') and s.endswith('"')):
                raise ExprError(f"line {ln.lineno}: .asciz needs string")
            return addr + len(s) - 2 + 1
        if d == '.align':
            if len(ln.operands) != 1:
                raise ExprError(f"line {ln.lineno}: .align needs 1 operand")
            n = parse_expr(ln.operands[0], self.symbols, addr)
            if n < 1 or (n & (n - 1)) != 0:
                raise ExprError(f"line {ln.lineno}: .align needs power of 2")
            return (addr + n - 1) & ~(n - 1)
        raise ExprError(f"line {ln.lineno}: unknown directive {ln.mnemonic}")

    def pass2(self):
        self.addr = 0
        self.bin = bytearray()
        for ln in self.lines:
            if ln.mnemonic is None:
                continue
            mn = ln.mnemonic
            if mn == '.EQU':
                continue
            if mn.startswith('.'):
                try:
                    self._dir_pass2(ln)
                except ExprError as e:
                    # Если сообщение уже содержит "line N:" — не дублируем
                    if re.match(r'^line \d+:', str(e)):
                        raise
                    raise ExprError(f"line {ln.lineno}: {e}")
            else:
                try:
                    code = self._encode(ln)
                except ExprError as e:
                    if re.match(r'^line \d+:', str(e)):
                        raise
                    raise ExprError(f"line {ln.lineno}: {e}")
                self._emit(code, ln.raw)

    def _emit(self, code: bytes, raw: str = ""):
        self.listing.append((self.addr, bytes(code), raw.rstrip()))
        self.bin.extend(code)
        self.addr += len(code)

    def _dir_pass2(self, ln: Line):
        d = ln.mnemonic.lower()
        if d == '.org':
            new_addr = parse_expr(ln.operands[0], self.symbols, self.addr)
            if new_addr < self.addr:
                raise ExprError(f"line {ln.lineno}: .org back not supported")
            pad = new_addr - self.addr
            if pad:
                self._emit(b'\x00' * pad, ln.raw)
            return
        if d == '.byte':
            data = bytearray()
            for op in ln.operands:
                v = parse_expr(op, self.symbols, self.addr)
                if not (0 <= v <= 0xFF):
                    raise ExprError(f"line {ln.lineno}: .byte value out of range: {v}")
                data.append(v)
            self._emit(bytes(data), ln.raw)
            return
        if d == '.word':
            data = bytearray()
            for op in ln.operands:
                v = parse_expr(op, self.symbols, self.addr)
                if not (0 <= v <= 0xFFFF):
                    raise ExprError(f"line {ln.lineno}: .word value out of range: {v}")
                data.append((v >> 8) & 0xFF)
                data.append(v & 0xFF)
            self._emit(bytes(data), ln.raw)
            return
        if d == '.asciz':
            s = ln.operands[0][1:-1]
            try:
                b = s.encode('latin-1', 'backslashreplace').decode('unicode_escape').encode('latin-1')
            except UnicodeDecodeError:
                b = s.encode('latin-1')
            self._emit(b + b'\x00', ln.raw)
            return
        if d == '.align':
            n = parse_expr(ln.operands[0], self.symbols, self.addr)
            pad = (-self.addr) & (n - 1)
            if pad:
                self._emit(b'\x00' * pad, ln.raw)
            return
        raise ExprError(f"line {ln.lineno}: unknown directive {ln.mnemonic}")

    def _encode(self, ln: Line) -> bytes:
        mn = ln.mnemonic
        ops = ln.operands
        addr = self.addr

        def need(n):
            if len(ops) != n:
                raise ExprError(f"line {ln.lineno}: {mn} needs {n} operands, got {len(ops)}")

        # --- Псевдонимы ---
        if mn == 'NOP':
            need(0)
            return bytes([0x00])

        if mn == 'ROL':
            need(1)
            rd = parse_reg(ops[0], range(8))
            if rd != 0:
                raise ExprError(f"line {ln.lineno}: ROL only for R0 (use ADC R{rd}, R0 instead)")
            return bytes([0x44])

        if mn == 'LSL':
            need(1)
            rd = parse_reg(ops[0], range(8))
            if rd != 0:
                raise ExprError(f"line {ln.lineno}: LSL only for R0 (use ADD R{rd}, R0 instead)")
            return bytes([0x40])

        # --- RESERVED ---
        if mn == 'FCH':
            raise ExprError(f"line {ln.lineno}: FCH is reserved (use FLAGS port)")

        # --- OUT const (OUT port8, v8) ---
        if mn == 'OUT' and len(ops) == 2:
            second = ops[1].strip()
            if not re.match(r'^[Rr][0-7]$', second):
                port = parse_expr(ops[0], self.symbols, addr)
                v = parse_expr(ops[1], self.symbols, addr)
                if not (0 <= port <= 0xFF):
                    raise ExprError(f"line {ln.lineno}: port8 out of range")
                if not (0 <= v <= 0xFF):
                    raise ExprError(f"line {ln.lineno}: v8 out of range")
                return bytes([OUT_CONST_OPCODE, port, v])

        if mn not in INSTR:
            raise ExprError(f"line {ln.lineno}: unknown mnemonic {mn}")
        base, length, fmt = INSTR[mn]

        if fmt == 'none':
            need(0)
            return bytes([base])
        if fmt == 'r0':
            need(0)
            return bytes([base])
        if fmt == 'rd':
            need(1)
            rd = parse_reg(ops[0], range(8))
            return bytes([base | rd])
        if fmt == 'rd_rs':
            need(2)
            rd = parse_reg(ops[0], range(8))
            rs = parse_reg(ops[1], range(8))
            if mn == 'MOV' and rd == rs:
                if rd == 0:
                    return bytes([0x00])  # NOP
                raise ExprError(
                    f"line {ln.lineno}: MOV R{rd}, R{rd} — source and destination "
                    f"are the same (reserved). Use NOP instead."
                )
            return bytes([base | (rd << 3) | rs])
        if fmt == 'rd_r0':
            need(2)
            rd = parse_reg(ops[0], range(4))
            rs = parse_reg(ops[1], range(8))
            if rs != 0:
                raise ExprError(f"line {ln.lineno}: second operand must be R0")
            if mn == 'SUB' and rd == 0:
                raise ExprError(f"line {ln.lineno}: SUB R0, R0 is reserved (use XOR R0, R0 for CLR)")
            if mn == 'OR' and rd == 0:
                raise ExprError(f"line {ln.lineno}: OR R0, R0 is reserved (use AND R0, R0 for TST)")
            if mn == 'CMP' and rd == 0:
                raise ExprError(f"line {ln.lineno}: CMP R0, R0 is reserved (useless)")
            return bytes([base | rd])
        if fmt == 'rd_v8':
            need(2)
            rd = parse_reg(ops[0], range(8))
            v = parse_expr(ops[1], self.symbols, addr)
            if not (0 <= v <= 0xFF):
                raise ExprError(f"line {ln.lineno}: v8 out of range")
            return bytes([base | rd, v])
        if fmt == 'rd_port8':
            need(2)
            rd = parse_reg(ops[0], range(8))
            p = parse_expr(ops[1], self.symbols, addr)
            if not (0 <= p <= 0xFF):
                raise ExprError(f"line {ln.lineno}: port8 out of range")
            return bytes([base | rd, p])
        if fmt == 'port8_rs':
            need(2)
            rs = parse_reg(ops[1], range(8))
            p = parse_expr(ops[0], self.symbols, addr)
            if not (0 <= p <= 0xFF):
                raise ExprError(f"line {ln.lineno}: port8 out of range")
            return bytes([base | rs, p])
        if fmt == 'port8_v8':
            need(2)
            p = parse_expr(ops[0], self.symbols, addr)
            v = parse_expr(ops[1], self.symbols, addr)
            if not (0 <= p <= 0xFF):
                raise ExprError(f"line {ln.lineno}: port8 out of range")
            if not (0 <= v <= 0xFF):
                raise ExprError(f"line {ln.lineno}: v8 out of range")
            return bytes([base, p, v])
        if fmt == 'v16':
            need(1)
            v = parse_expr(ops[0], self.symbols, addr)
            if not (0 <= v <= 0xFFFF):
                raise ExprError(f"line {ln.lineno}: v16 out of range")
            return bytes([base, (v >> 8) & 0xFF, v & 0xFF])
        if fmt == 'v8':
            need(1)
            v = parse_expr(ops[0], self.symbols, addr)
            if not (0 <= v <= 0xFF):
                raise ExprError(f"line {ln.lineno}: v8 out of range")
            return bytes([base, v])
        if fmt == 'p8_v16':
            need(2)
            p = parse_expr(ops[0], self.symbols, addr)
            v = parse_expr(ops[1], self.symbols, addr)
            if not (0 <= p <= 0xFF):
                raise ExprError(f"line {ln.lineno}: p8 out of range")
            if not (0 <= v <= 0xFFFF):
                raise ExprError(f"line {ln.lineno}: v16 out of range")
            return bytes([base, p, (v >> 8) & 0xFF, v & 0xFF])
        if fmt == 'ccc_v16':
            need(1)
            v = parse_expr(ops[0], self.symbols, addr)
            if not (0 <= v <= 0xFFFF):
                raise ExprError(f"line {ln.lineno}: v16 out of range")
            return bytes([base, (v >> 8) & 0xFF, v & 0xFF])
        if fmt == 'r0_v8':
            need(2)
            rd = parse_reg(ops[0], range(8))
            if rd != 0:
                raise ExprError(f"line {ln.lineno}: {mn} only for R0")
            v = parse_expr(ops[1], self.symbols, addr)
            if not (0 <= v <= 0xFF):
                raise ExprError(f"line {ln.lineno}: v8 out of range")
            return bytes([base, v])            
        raise ExprError(f"line {ln.lineno}: internal error: format {fmt}")

    def assemble(self, path):
        self.parse_file(path)
        self.pass1()
        self.pass2()

    def write_bin(self, path):
        with open(path, 'wb') as f:
            f.write(self.bin)
        print(f"OK: {len(self.bin)} bytes -> {path}")

    def write_lst(self, path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write("; Listing\n")
            f.write("; ADDR | BYTES | SOURCE\n")
            for addr, code, raw in self.listing:
                hexb = ' '.join(f'{b:02X}' for b in code)
                f.write(f"{addr:04X}  {hexb:<12}  {raw}\n")
        print(f"Listing -> {path}")

# ============================================================
# 8. main
# ============================================================

def main():
    ap = argparse.ArgumentParser(description="compiler.py — ассемблер для ВМ (ISA v1.5)")
    ap.add_argument('input', help="входной .asm")
    ap.add_argument('-o', '--output', default=None, help="выходной .bin")
    ap.add_argument('-l', '--listing', default=None, help="листинг .lst")
    args = ap.parse_args()

    out_bin = args.output or (args.input.rsplit('.', 1)[0] + '.bin')
    asm = Assembler()
    try:
        asm.assemble(args.input)
        asm.write_bin(out_bin)
        if args.listing:
            asm.write_lst(args.listing)
    except ExprError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == '__main__':
    main()           