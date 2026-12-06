"""EDA 接入层：封装嘉立创EDA专业版 CLI。"""
from .client import EdaError, Envelope, detect, doctor, find_executable, mode_query, run

__all__ = ["EdaError", "Envelope", "detect", "doctor", "find_executable", "mode_query", "run"]
