"""Run the four agents in order: research -> scrape -> clean -> analyse.

    python main.py            # tiny pilot batch (default, a few rows per source)
    python main.py --full     # bigger batch (25 per query, all keywords)
    python main.py --no-ai    # skip the optional Claude summary
"""
import argparse

from agents import analysis_agent, data_agent, research_agent, scraper_agent


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--full", action="store_true", help="collect a bigger batch instead of the pilot")
    ap.add_argument("--no-ai", action="store_true", help="do not call the Claude API")
    args = ap.parse_args()
    pilot = not args.full

    print("=== 1/4 Research agent ===")
    research_agent.run(pilot=pilot)
    print("\n=== 2/4 Scraper agent ===")
    scraper_agent.run(pilot=pilot)
    print("\n=== 3/4 Data agent ===")
    data_agent.run(pilot=pilot)
    print("\n=== 4/4 Audience analysis agent ===")
    report = analysis_agent.run(pilot=pilot, use_ai=not args.no_ai)
    print(f"\nAll done. Open {report} to read the results.")


if __name__ == "__main__":
    main()
