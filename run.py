"""Start the call and, on the patient computer, the local landmark receiver."""
import argparse
import asyncio
import errno
import socket
from signaling.server import main as call
from recognizer.server import listener
from setup_tracking import setup


def bind_word_port(sock, port):
    """Keep the chosen port reserved until the local WebSocket server takes it."""
    try:
        sock.bind(('127.0.0.1', port))
    except OSError as error:
        if error.errno not in (errno.EADDRINUSE, 10048):
            raise
        sock.bind(('127.0.0.1', 0))
        print(f'Port {port} is busy. Using port {sock.getsockname()[1]} for both views.', flush=True)


async def main(args):
    if args.words or args.phrases:
        from setup_tracking import VENDOR, FILES, MODEL, valid
        missing = [f for f in [MODEL]+FILES if not valid(VENDOR/f)]
        if missing:
            raise SystemExit('Missing local MediaPipe assets: '+', '.join(missing))
        if args.phrases:
            from recognizer.phrases import PhraseModel, receive_phrases as receiver, MODEL
            if not MODEL.exists():
                raise SystemExit('Train locally first with python -m training.train_phrases')
            model = PhraseModel()
            print(f'Phrase test loaded {len(model.labels)} signs. Review the complete sentence.',flush=True)
        else:
            from recognizer.word_test import HandModel, receive_words as receiver
            model = HandModel()
            print(f'Word test loaded {len(model.labels)} signs. Review every prediction.',flush=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            bind_word_port(sock, args.port)
            return await call(args, word_handler=lambda ws: receiver(ws,model),
                              bound_socket=sock)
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
    from pathlib import Path
    args.phrases = (Path(__file__).parent/'models/phrases/clinical.npz').is_file()
    async with listener(args.port, phrases=args.phrases):
        print('Local landmark receiver listening on port 8000')
        await call(args)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--port', type=int, default=5173)
    cli.add_argument('--open-tabs', action='store_true', help='Open both views when the word test is ready')
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--phrases', action='store_true', help='Local two-tab clinical phrase test')
    group.add_argument('--words', action='store_true', help='Local two-tab ISL500 word test')
    group.add_argument('--practice', action='store_true', help='Local demo with labelled sample inputs')
    group.add_argument('--lan', action='store_true')
    group.add_argument('--connect', metavar='HOST:PORT')
    try:
        asyncio.run(main(cli.parse_args()))
    except KeyboardInterrupt:
        pass
