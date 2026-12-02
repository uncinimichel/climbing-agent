"""Self-improvement loops and checks (spec "Self-improvement loops").

    python -m research.loops.run <agent> [--rounds 1] [--max-calls 60]   propose a prompt change
    python -m research.loops.accept <agent> <proposal-dir> --reviewer NAME
    python -m research.loops.integration [research_id]                    end-to-end + lineage check
    python -m research.loops.cleantext <research_id> [--write]           cleaned-text quote check

Loops write only under research-data/_loops/ and never edit a tracked prompt, gold set,
pass mark, scorer or schema. Anything that calls a stage action passes the agent actor
explicitly (AGENT below): the command line's default actor is a human.
"""
AGENT = {"kind": "agent", "name": "loop-runner"}
