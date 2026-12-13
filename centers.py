"""Build the ashram / wellness centre database, then read the centres' own
websites for their packages, prices and how they run them.

    python centers.py                          # small pilot: Uttarakhand + Kerala
    python centers.py --states "Goa" "Andhra Pradesh"
    python centers.py --full                   # 10 main wellness states, more websites
    python centers.py --skip-programs          # only the centre list
    python centers.py --no-google              # do not use Google Places even if a key is set

Only public business information about the centres is collected, never
details of individual customers.
"""
import argparse

from agents import centers_agent, programs_agent


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--states", nargs="+", metavar="STATE",
                    help="states to search, e.g. Kerala \"Tamil Nadu\" (default: pilot states)")
    ap.add_argument("--full", action="store_true", help="bigger run: 10 states, up to 150 websites")
    ap.add_argument("--skip-programs", action="store_true", help="do not read centre websites for offers")
    ap.add_argument("--no-google", action="store_true", help="skip Google Places")
    args = ap.parse_args()
    pilot = not args.full

    unknown = [s for s in args.states or [] if s not in centers_agent.STATES]
    if unknown:
        ap.error(f"unknown state(s): {unknown}. Use one of: {', '.join(centers_agent.STATES)}")

    print("=== 1/2 Centers agent ===")
    centers_agent.run(states=args.states, pilot=pilot, use_google=not args.no_google)
    if not args.skip_programs:
        print("\n=== 2/2 Programs agent ===")
        programs_agent.run(pilot=pilot)
    print("\nAll done. Open the output folder: centers.csv, programs.csv, center_signals.csv "
          "and the two *_report.md files.")


if __name__ == "__main__":
    main()
