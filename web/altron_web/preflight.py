"""Operator CLI: fail closed before launching a proposed HTTPS deployment.

Run: python -m altron_web.preflight --strict
"""
import argparse
import json
import sys
from .operations import inspect_configuration


def main(argv=None):
    parser=argparse.ArgumentParser(description='ALTRON production configuration validation')
    parser.add_argument('--strict',action='store_true',help='exit nonzero when configuration is unsafe')
    args=parser.parse_args(argv)
    report=inspect_configuration()
    print(json.dumps(report,indent=2))
    return 1 if args.strict and not report['ready'] else 0


if __name__ == '__main__':
    sys.exit(main())
