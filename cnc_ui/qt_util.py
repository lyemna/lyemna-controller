# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Small Qt helpers shared by the widgets. Doesn't import theme.py, so it
is kept (not reloaded) when the interface theme changes."""

import warnings


def connect_while(signal, owner, slot):
    """Connect `signal` to `slot` (a lambda or closure) for as long as
    `owner` (a QObject) exists.

    Qt drops a connection by itself when the receiver of a bound method is
    deleted, but not one to a lambda: the lambda would keep running and
    touch deleted widgets. Signals from objects that outlive the UI (the
    LinuxCNC bridge, the settings stores) must therefore use a bound method
    or this helper - the UI is rebuilt when the interface theme changes."""
    connection = signal.connect(slot)
    owner.destroyed.connect(lambda *_: _disconnect(signal, connection))
    return connection


def _disconnect(signal, connection):
    # At exit the sender may be deleted first: nothing left to disconnect.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            signal.disconnect(connection)
        except (RuntimeError, TypeError):
            pass
