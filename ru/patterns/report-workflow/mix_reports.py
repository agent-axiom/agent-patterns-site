"""Reweight two saved outcomes at the original budget of nine units."""

from experiment import ROOT, compare, read, summarize


def main():
    runs = compare(read(ROOT / "test.json"), read(ROOT / "test-goals.json"),
                   read(ROOT / "records-test.json"), read(ROOT / "policy.json")["selected"],
                   budget=9)["runs"]
    print("T2 T3  mode      cost  accepted  cost/accepted")
    for n in (2, 3):
        for run in runs:
            rows = {row["id"]: row for row in run["rows"]}
            result = summarize([rows["T2"]] * n + [rows["T3"]] * (10 - n))
            cost, accepted = result["cost"], result["accepted"]
            price = f"{cost / accepted:.2f}" if accepted else "—"
            print(f"{n:2} {10 - n:2}  {run['mode']:8}  {cost:4}  {accepted:2}/10     {price}")


if __name__ == "__main__":
    main()
