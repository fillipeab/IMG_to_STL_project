"""Põe tests/ e a raiz do projeto no caminho de importação."""
import os
import sys

HERE = os.path.dirname(__file__)
for p in (HERE, os.path.abspath(os.path.join(HERE, ".."))):
    if p not in sys.path:
        sys.path.insert(0, p)
