"""Interactive local AI activation. No keys are persisted or shown in logs."""
import getpass
import os
import socket
import sys
from threading import Timer
import webbrowser

from axenqo import ai, config
import server


def main():
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1', config.PORT)) == 0:
            print('AXENQO is already running. Stop the previous local server first, then retry.')
            return 1
    if not config.deepseek_key():
        print('Enter your DeepSeek API key privately. Input is hidden and not saved to disk.')
        key = getpass.getpass('DeepSeek API key: ').strip()
        if not key:
            print('No key entered; no paid model calls were made.')
            return 1
        os.environ['DEEPSEEK_API_KEY'] = key
        del key
    try:
        # Harmless synthetic text, never real user briefs. One small model call verifies actual inference.
        ai.generate('Return the word OK as a short connectivity check.', 'Connectivity check only.')
    except ai.AIError as err:
        print('AI activation failed:', err)
        return 1
    print('DeepSeek inference verified. Starting AXENQO in live AI mode. Solana escrow remains DEVNET ONLY.')
    server.init()
    httpd = server.make_server()
    Timer(.5, lambda: webbrowser.open(config.origin())).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
