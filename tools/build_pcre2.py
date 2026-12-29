#!/usr/bin/env python3
"""Compile dual-arch (Win x64 + Win x86) pcre2-8.dll with UTF-8, UCP, and JIT via zig cc."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PCRE2_SRC = ROOT / "compare" / "pcre2" / "src"
OUT_X64 = ROOT / "assets" / "native" / "x64" / "pcre2-8.dll"
OUT_X86 = ROOT / "assets" / "native" / "x86" / "pcre2-8.dll"
STAGE = ROOT / "tests" / "_tmp" / "pcre2_build"

C_SOURCES = [
    "pcre2_auto_possess.c",
    "pcre2_chartables.c",
    "pcre2_chkdint.c",
    "pcre2_compile.c",
    "pcre2_config.c",
    "pcre2_context.c",
    "pcre2_convert.c",
    "pcre2_dfa_match.c",
    "pcre2_error.c",
    "pcre2_extuni.c",
    "pcre2_find_bracket.c",
    "pcre2_jit_compile.c",
    "pcre2_maketables.c",
    "pcre2_match.c",
    "pcre2_match_data.c",
    "pcre2_newline.c",
    "pcre2_ord2utf.c",
    "pcre2_pattern_info.c",
    "pcre2_script_run.c",
    "pcre2_serialize.c",
    "pcre2_string_utils.c",
    "pcre2_study.c",
    "pcre2_substitute.c",
    "pcre2_substring.c",
    "pcre2_tables.c",
    "pcre2_ucd.c",
    "pcre2_valid_utf.c",
    "pcre2_xclass.c",
]

CONFIG_H = r"""#ifndef PCRE2_CONFIG_H_DIT
#define PCRE2_CONFIG_H_DIT
#define HAVE_INTTYPES_H 1
#define HAVE_LIMITS_H 1
#define HAVE_STDINT_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_SYS_STAT_H 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_WINDOWS_H 1
#define HAVE_MEMMOVE 1
#define HAVE_STRERROR 1
#define SUPPORT_PCRE2_8 1
#define SUPPORT_UNICODE 1
#define SUPPORT_JIT 1
#define PCRE2_CODE_UNIT_WIDTH 8
#define LINK_SIZE 2
#define HEAP_LIMIT 20000000
#define MATCH_LIMIT 10000000
#define MATCH_LIMIT_DEPTH 10000000
#define MAX_NAME_SIZE 128
#define MAX_NAME_COUNT 10000
#define MAX_VARLOOKBEHIND 255
#define NEWLINE_DEFAULT 5
#define PARENS_NEST_LIMIT 250
#define PCRE2GREP_BUFSIZE 20480
#define PCRE2GREP_MAX_BUFSIZE 1048576
#define STDC_HEADERS 1
#endif
"""

def prepare_stage():
    STAGE.mkdir(parents=True, exist_ok=True)
    # Copy pcre2.h.generic -> pcre2.h and pcre2_chartables.c.dist -> pcre2_chartables.c
    shutil.copy2(PCRE2_SRC / "pcre2.h.generic", STAGE / "pcre2.h")
    shutil.copy2(PCRE2_SRC / "pcre2_chartables.c.dist", STAGE / "pcre2_chartables.c")
    (STAGE / "config.h").write_text(CONFIG_H, encoding="utf-8")

def build_arch(target: str, out_dll: Path):
    out_dll.parent.mkdir(parents=True, exist_ok=True)
    srcs = []
    for name in C_SOURCES:
        if name == "pcre2_chartables.c":
            srcs.append(str(STAGE / "pcre2_chartables.c"))
        else:
            srcs.append(str(PCRE2_SRC / name))
    cmd = [
        "zig", "cc",
        "-target", target,
        "-shared", "-O3", "-s",
        "-DHAVE_CONFIG_H",
        "-DPCRE2_CODE_UNIT_WIDTH=8",
        "-I", str(STAGE),
        "-I", str(PCRE2_SRC),
        "-o", str(out_dll),
        *srcs,
    ]
    print(f"[build_pcre2] Building {target} -> {out_dll} ...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr, file=sys.stderr)
        sys.exit(res.returncode)
    size_kb = out_dll.stat().st_size / 1024.0
    print(f"[build_pcre2] OK: {out_dll} ({size_kb:.1f} KB)")

def main():
    if not PCRE2_SRC.exists():
        print(f"Missing PCRE2 source at {PCRE2_SRC}", file=sys.stderr)
        sys.exit(1)
    prepare_stage()
    build_arch("x86_64-windows-gnu", OUT_X64)
    build_arch("x86-windows-gnu", OUT_X86)
    shutil.rmtree(STAGE, ignore_errors=True)

if __name__ == "__main__":
    main()
