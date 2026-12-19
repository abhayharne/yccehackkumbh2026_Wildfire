"""Start the call and, on the patient computer, the local landmark receiver."""
import argparse
import asyncio
from signaling.server import main as call
from recognizer.server import listener, MODEL
from recognizer.openhands import MODEL as OPENHANDS_MODEL
from setup_tracking import setup


async def main(args):
    if args.connect:
        return await call(args)
    if args.practice:
        async with listener(args.port,model_path=None,practice=True):
            print(f'Practice only: http://127.0.0.1:{args.port}/patient?room=demo&practice=1')
            return await call(args)
    try:
        setup()
    except (OSError, ValueError) as error:
        print('Tracking unavailable. Check internet and rerun python setup_tracking.py.',error)
    use_openhands = args.openhands or (not MODEL.exists() and OPENHANDS_MODEL.is_file())
    async with listener(args.port,openhands=use_openhands):
        print('Local landmark receiver listening on port 8000')
        await call(args)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--port', type=int, default=5173)
    cli.add_argument('--openhands',action='store_true',help='Use pretrained INCLUDE single-sign mode')
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--practice', action='store_true', help='Local demo with labelled sample inputs')
    group.add_argument('--lan', action='store_true')
    group.add_argument('--connect', metavar='HOST:PORT')
    try:
        args=cli.parse_args()
        if args.openhands and (args.practice or args.connect):
            cli.error('--openhands runs on the patient host, separately from practice.')
        if args.openhands and not OPENHANDS_MODEL.is_file():
            cli.error('Run python setup_openhands.py first.')
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
