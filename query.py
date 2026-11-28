"""query.py - ask the Punjab knowledge base a question from the command line.

    python query.py "Which district had the highest wheat yield in 2019?"
    python query.py "How did rice area in Sangrur change between 1997 and 2019?"
    python query.py "Where does Ludhiana's 2018 wheat production figure come from?"
"""
from agents.query_agent import main

if __name__ == "__main__":
    raise SystemExit(main())
