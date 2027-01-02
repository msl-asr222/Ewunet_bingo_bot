CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT PRIMARY KEY,
    telegram_username TEXT,
    full_name TEXT,
    phone_number TEXT UNIQUE,
    phone_verified INTEGER NOT NULL DEFAULT 0,
    bonus_claimed INTEGER NOT NULL DEFAULT 0,
    is_blocked INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS wallets (
    user_id BIGINT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    real_balance NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (real_balance >= 0),
    bonus_balance NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (bonus_balance >= 0),
    total_deposited NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (total_deposited >= 0),
    total_withdrawn NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (total_withdrawn >= 0),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS rounds (
    round_id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL DEFAULT 'real' CHECK (mode IN ('real', 'demo')),
    stake_amount NUMERIC(12, 2) NOT NULL CHECK (stake_amount > 0),
    prize_pool NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (prize_pool >= 0),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'calling', 'settled', 'cancelled')),
    called_numbers_json TEXT NOT NULL DEFAULT '[]',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    settled_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS round_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id INTEGER NOT NULL REFERENCES rounds(round_id) ON DELETE CASCADE,
    card_no INTEGER NOT NULL CHECK (card_no BETWEEN 1 AND 200),
    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    stake_from_bonus NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    stake_from_real NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    locked_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (round_id, card_no)
);

CREATE TABLE IF NOT EXISTS transactions (
    tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_ref TEXT NOT NULL UNIQUE,
    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    tx_type TEXT NOT NULL CHECK (
        tx_type IN (
            'bonus_grant',
            'deposit',
            'withdraw',
            'stake_bonus',
            'stake_real',
            'win_payout',
            'win_split',
            'refund',
            'admin_adjust'
        )
    ),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'completed')),
    payment_method TEXT,
    reference_note TEXT,
    round_id INTEGER REFERENCES rounds(round_id),
    reviewed_by BIGINT,
    reviewed_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_tx_user_created ON transactions(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tx_status ON transactions(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cards_round_user ON round_cards(round_id, user_id);
