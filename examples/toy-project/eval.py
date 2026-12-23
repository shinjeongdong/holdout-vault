"""채점 프로그램 (Holdout Vault 봉인 대상).

사용법: python eval.py predictions.csv
predictions.csv에는 test.csv와 같은 순서로 label 열만 들어 있어야 한다.
"""
import csv
import sys

with open("data/test.csv", encoding="utf-8-sig") as f:
    y_true = [int(row["label"]) for row in csv.DictReader(f)]
with open(sys.argv[1], encoding="utf-8-sig") as f:
    y_pred = [int(row["label"]) for row in csv.DictReader(f)]

acc = sum(p == y for p, y in zip(y_pred, y_true)) / len(y_true)
print(f"test accuracy = {acc:.3f}")
