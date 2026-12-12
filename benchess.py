import glob
import math
import os
import shutil
import time
import chess
import chess.engine
import chess.pgn

# ==========================================
# EQUAL-STRENGTH GAUNTLET SETTINGS
# ==========================================
MILKFISH_CMD = ["python3", "/home/meezo/wcentury/Windows-Century/chessi.py"]
GAMES_PER_OPPONENT = 12   # 12 games x 3 opponents = 36 games (~2-3 mins total)
MILKFISH_DEPTH = 5
PGN_OUTPUT = "milkfish_equal_gauntlet.pgn"

# Calibrated equal-strength Stockfish bots (~900 to ~1,100 Elo)
EQUAL_OPPONENTS = [
    ("Stockfish_Lv0_D1 (~900 Elo)", 0, 1, 900),
    ("Stockfish_Lv0_D2 (~1000 Elo)", 0, 2, 1000),
    ("Stockfish_Lv1_D2 (~1100 Elo)", 1, 2, 1100),
]

PIECE_VALS = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

def find_stockfish() -> str:
    if shutil.which("stockfish"):
        return "stockfish"
    patterns = [
        os.path.expanduser("~/.config/org.encroissant.app/engines/*stockfish*"),
        os.path.expanduser("~/.local/share/org.encroissant.app/engines/*stockfish*"),
        "/usr/games/stockfish",
        "/usr/bin/stockfish",
    ]
    for pat in patterns:
        for m in glob.glob(pat):
            if os.path.isfile(m) and os.access(m, os.X_OK):
                return m
    raise FileNotFoundError("Could not find Stockfish binary!")

def material_diff(board: chess.Board, is_white: bool) -> int:
    white_mat = sum(len(board.pieces(pt, chess.WHITE)) * v for pt, v in PIECE_VALS.items())
    black_mat = sum(len(board.pieces(pt, chess.BLACK)) * v for pt, v in PIECE_VALS.items())
    return (white_mat - black_mat) if is_white else (black_mat - white_mat)

def estimate_elo(opponent_elos: list[int], scores: list[float]) -> tuple[float, float]:
    low, high = 100.0, 3500.0
    for _ in range(60):
        mid = (low + high) / 2
        expected = sum(1.0 / (1.0 + 10 ** ((opp - mid) / 400.0)) for opp in opponent_elos)
        if expected < sum(scores):
            low = mid
        else:
            high = mid
    elo = (low + high) / 2
    margin = 1.96 * (400.0 / math.sqrt(max(1, len(scores))))
    return elo, margin

def run_and_score():
    sf_path = find_stockfish()
    milkfish = chess.engine.SimpleEngine.popen_uci(MILKFISH_CMD)
    stockfish = chess.engine.SimpleEngine.popen_uci(sf_path)

    total_games = 0
    wins = 0
    short_wins = 0
    early_sac_wins = 0
    total_sac_wins = 0
    draws = 0
    bad_draws = 0

    opponent_elos = []
    scores = []
    pgn_games = []

    print("=== PLAYING EQUAL-STRENGTH GAUNTLET FOR OFFICIAL SPCC EAS ===\n")
    start_all = time.time()

    for opp_name, skill_lvl, sf_depth, opp_elo in EQUAL_OPPONENTS:
        stockfish.configure({"UCI_LimitStrength": False, "Skill Level": skill_lvl})
        w, d, l = 0, 0, 0

        for idx in range(GAMES_PER_OPPONENT):
            is_white = (idx % 2 == 0)
            board = chess.Board()
            game = chess.pgn.Game()
            game.headers["Event"] = "Milkfish Official EAS Gauntlet"
            game.headers["White"] = "Milkfish" if is_white else opp_name
            game.headers["Black"] = opp_name if is_white else "Milkfish"
            node = game

            ply = 0
            had_early_sac = False
            had_any_sac = False

            while not board.is_game_over(claim_draw=True) and ply < 200:
                milkfish_turn = (board.turn == chess.WHITE) == is_white
                if milkfish_turn:
                    res = milkfish.play(board, chess.engine.Limit(depth=MILKFISH_DEPTH))
                else:
                    res = stockfish.play(board, chess.engine.Limit(depth=sf_depth))

                board.push(res.move)
                node = node.add_variation(res.move)
                ply += 1

                diff = material_diff(board, is_white)
                if ply % 2 == (0 if is_white else 1) and diff <= -2:
                    had_any_sac = True
                    if ply <= 40:
                        had_early_sac = True

            outcome = board.outcome(claim_draw=True)
            res_str = outcome.result() if outcome else "1/2-1/2"
            game.headers["Result"] = res_str
            pgn_games.append(game)

            total_games += 1
            full_moves = (ply + 1) // 2

            won = (res_str == "1-0" and is_white) or (res_str == "0-1" and not is_white)
            drew = (res_str == "1/2-1/2")

            if won:
                wins += 1
                w += 1
                score = 1.0
                if full_moves <= 60:
                    short_wins += 1
                if had_early_sac:
                    early_sac_wins += 1
                if had_any_sac:
                    total_sac_wins += 1
            elif drew:
                draws += 1
                d += 1
                score = 0.5
                if full_moves <= 40:
                    bad_draws += 1
            else:
                l += 1
                score = 0.0

            opponent_elos.append(opp_elo)
            scores.append(score)
            print(f"[{opp_name}] Game {idx + 1}/{GAMES_PER_OPPONENT}: {res_str} ({full_moves} moves)")

        print(f"--> vs {opp_name}: +{w} ={d} -{l}\n")

    milkfish.quit()
    stockfish.quit()

    with open(PGN_OUTPUT, "w", encoding="utf-8") as f:
        for g in pgn_games:
            print(g, file=f, end="\n\n")

    elo, margin = estimate_elo(opponent_elos, scores)
    early_sac_pct = (early_sac_wins / wins * 100) if wins else 0.0
    total_sac_pct = (total_sac_wins / wins * 100) if wins else 0.0
    short_win_pct = (short_wins / wins * 100) if wins else 0.0
    bad_draw_pct = (bad_draws / max(1, total_games) * 100)

    eas_score = int(
        (early_sac_pct * 3500)
        + (total_sac_pct * 2500)
        + (short_win_pct * 2000)
        - (bad_draw_pct * 1500)
    )

    elapsed = time.time() - start_all
    print("==========================================")
    print(f"OFFICIAL MILKFISH ELO & SPCC EAS ({elapsed:.1f}s)")
    print("==========================================")
    print(f"Games Played    : {total_games} (+{wins} ={draws} -{total_games - wins - draws})")
    print(f"Estimated Elo   : {elo:.0f} (+/- {margin:.0f})")
    print(f"Early Sacs Wins : {early_sac_pct:.1f}%")
    print(f"Total Sacs Wins : {total_sac_pct:.1f}%")
    print(f"Short Wins <=60m: {short_win_pct:.1f}%")
    print(f"Bad Draws <=40m : {bad_draw_pct:.1f}%")
    print("------------------------------------------")
    print(f"OFFICIAL EAS    : {eas_score:,}  (Stockfish ~190k | Patricia ~430k)")
    print(f"Saved PGN to    : {PGN_OUTPUT}")
    print("==========================================")

if __name__ == "__main__":
    run_and_score()
