"""Start the call and, on the patient computer, the local landmark receiver."""
import argparse
import asyncio
from signaling.server import main as call
from recognizer.server import listener
from setup_tracking import setup


async def main(args):
    if args.connect:
        return await call(args)
    try:
        setup()
    except (OSError, ValueError) as error:
        print('Tracking unavailable. Check internet and rerun python setup_tracking.py.',error)
    async with listener(args.port):
        print('Local landmark receiver listening on port 8000')
        await call(args)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--port', type=int, default=5173)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--lan', action='store_true')
    group.add_argument('--connect', metavar='HOST:PORT')
    try:
        asyncio.run(main(cli.parse_args()))
    except KeyboardInterrupt:
        pass
