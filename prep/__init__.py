# -*- coding: utf-8 -*-
"""备课模式 C01—C06。与 answer/、assess/ 无耦合，只读 answer/kp.json 的知识点。

    from prep.cli import main
"""
from .cards import Course, default_course
from .models import (LessonPlan, TaskCard, Objective, ObjectiveSelection,
                     Phase, Advice)
from .selection import ObjectiveBoard, build_board, board_all, publish_issues

__all__ = ["Course", "default_course", "LessonPlan", "TaskCard", "Objective",
           "ObjectiveSelection", "ObjectiveBoard", "build_board", "board_all",
           "publish_issues", "Phase", "Advice"]
