#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_density.py

Leaf-Node — the measure of "how much content" and the rule "the side with more content wins"
(v1.7.9.4, block P3a). Pure functions: standard library only, no file, no log, no state. Nothing
here changes an argument.

Why it exists. Two stores can hold the same day: raw/ (the old access, garminconnect) and the Personal
store. The concept (6.2) decides per key of the raw day, i.e. per endpoint section: the higher stage
wins, at the same stage the side with more real values wins, and at a real tie garminconnect wins.
This module holds that rule once; the resolver of the summary (garmin_writer) and the readers of the
broker use it, nobody keeps a second copy. The stages (high / medium / low / failed) are worked out by
quality/_assess.assess_quality_fields; a leaf may not import it, so the caller passes them in and this
module only knows their order.

Two counts, because there are two questions:
  value_count(node)       every leaf that is not None and not "" (0 and False are values): the guard of
                          the Personal writer ("never replace a stored day by one with fewer values").
                          A text counts as a value there, so an id or a date counts too: right for a
                          data-loss guard, wrong for "which side holds more content".
  real_value_count(node)  only measured values: a finite int or float, never a bool, never a text. Ids and
                          dates written as text, status texts and truth values are scaffold and do not
                          count (decided by the maintainer, 2026-12-06, "M2"). The measure compares two
                          sides of the same key; it does not judge whether a value is right. A key whose
                          content is only text counts 0 on both sides: a tie, so garminconnect wins.
                          Known bias, not corrected here: the Personal side has other names and shapes at
                          some keys (SpO2 has more names, body battery pairs instead of triplets), so the
                          count favours one side or the other there; the caller can switch the stage off
                          for a key (density_only) and the documentation names the bias.
  Both go through a nested dict, list or tuple; a cycle or a nesting deeper than the interpreter allows is
  a RecursionError (the arguments are parsed JSON).

Public functions and names:
  STAGE_RANK                    {"high": 3, "medium": 2, "low": 1, "failed": 0}
  stage_rank(label)           -> int | None      None for no or an unknown label (also a non-text)
  is_empty(value)             -> bool            None, "", [] and {} are empty; 0 and False are values
  value_count(node)           -> int
  real_value_count(node)      -> int
  richer(first, second, first_stage=None, second_stage=None) -> bool
                                True only when `second` wins: a strictly higher stage (only when both
                                stages are known and differ), otherwise strictly more real values.
                                Every other case, a tie included, is False: `first` wins. The caller puts
                                garminconnect (raw/) first.
  merge_sides(first, second, first_stages=None, second_stages=None, density_only=()) -> (dict, dict)
                                One dict from two raw days and {key: "first" | "second"}, the side each
                                key came from. Per key of both dicts (the keys of first in their order,
                                then those only second has):
                                  - "date" is never decided: it stays first's (second's if first has none);
                                  - a key that only one side holds with content comes from that side;
                                  - a key both sides hold empty: first's value stays (second's if first has
                                    no such key), so no key is lost;
                                  - a key both sides hold with content: richer() decides, with the stages
                                    of that key from first_stages / second_stages (dicts key -> label) unless
                                    the key is in density_only (then only the real values count).
                                Arguments and their values are not changed and not copied: the result holds
                                the very objects of the inputs.
  Wrong arguments are a TypeError with a fixed text (the dicts, the stage dicts or None, density_only as a
  set, list, tuple or frozenset of texts, never one text), never a silent wrong answer.
"""

import math

STAGE_RANK = {"high": 3, "medium": 2, "low": 1, "failed": 0}

_TXT_DICT = "merge_sides: first and second must be dicts"
_TXT_STAGES = "merge_sides: the stages must be None or a dict (key -> label)"
_TXT_ONLY = "merge_sides: density_only must be a set, list, tuple or frozenset of texts"


def stage_rank(label):
    """The order of a stage label (high 3, medium 2, low 1, failed 0), None for no or an unknown label."""
    if not isinstance(label, str):
        return None
    return STAGE_RANK.get(label)


def is_empty(value):
    """None, "", [] and {} are empty; 0 and False are values."""
    return value is None or value == "" or value == [] or value == {}


def value_count(node):
    """The number of values in a parsed JSON: anything but None and "" (0 and False count); containers count by their content."""
    if isinstance(node, dict):
        return sum(value_count(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return sum(value_count(v) for v in node)
    return 0 if node is None or node == "" else 1


def real_value_count(node):
    """The number of measured values in a parsed JSON: finite ints and floats (no bool, no text); containers count by their content."""
    if isinstance(node, dict):
        return sum(real_value_count(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return sum(real_value_count(v) for v in node)
    if isinstance(node, bool):
        return 0
    if isinstance(node, int):                    # math.isfinite would raise OverflowError for an int beyond a float
        return 1
    return 1 if isinstance(node, float) and math.isfinite(node) else 0


def richer(first, second, first_stage=None, second_stage=None):
    """True only when `second` wins over `first` (see the module docstring); a tie and every other case: False."""
    rank_first, rank_second = stage_rank(first_stage), stage_rank(second_stage)
    if rank_first is not None and rank_second is not None and rank_first != rank_second:
        return rank_second > rank_first
    return real_value_count(second) > real_value_count(first)


def merge_sides(first, second, first_stages=None, second_stages=None, density_only=()):
    """One raw day from two, the side with more content per key; see the module docstring."""
    if not isinstance(first, dict) or not isinstance(second, dict):
        raise TypeError(_TXT_DICT)
    for stages in (first_stages, second_stages):
        if stages is not None and not isinstance(stages, dict):
            raise TypeError(_TXT_STAGES)
    if not isinstance(density_only, (set, list, tuple, frozenset)) or not all(isinstance(k, str) for k in density_only):
        raise TypeError(_TXT_ONLY)

    merged, winners = {}, {}
    for key in [*first, *(k for k in second if k not in first)]:
        in_first, in_second = key in first, key in second
        if key == "date":
            side = "first" if in_first else "second"
            merged[key] = first[key] if in_first else second[key]
            winners[key] = side
            continue
        first_empty = not in_first or is_empty(first[key])
        second_empty = not in_second or is_empty(second[key])
        if first_empty and second_empty:
            side = "first" if in_first else "second"
        elif first_empty:
            side = "second"
        elif second_empty:
            side = "first"
        else:
            use_stage = key not in density_only
            first_stage = first_stages.get(key) if use_stage and first_stages else None
            second_stage = second_stages.get(key) if use_stage and second_stages else None
            side = "second" if richer(first[key], second[key], first_stage, second_stage) else "first"
        merged[key] = first[key] if side == "first" else second[key]
        winners[key] = side
    return merged, winners
