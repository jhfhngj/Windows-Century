import random
import sys
import time
import chess

seek = [
    "i am milkfish. milkfish found dangerous move.",
    "Goodbye, piece.",
    "find the check",
    "i must, I must, I MUST, I MUST FIND THE GOOD MOVE",
    "bye piece",
    "sacrifice the king.",
    "Would you like to go to the place where pieces get recycled",
]
hide = [
    "i cannot find a good enough move. i must. i will.",
    "WHY" * 30,
    "Must.Must.Must.Must.Find.A.Better.Move",
    "info string Not a good enough move",
    "send all the help you can get",
    "press ctrl+q to win",
    "when will i find a better move now.",
]

DEFAULT_DEPTH = 6
QUIET_DEPTH = 2  # Fast lookahead when no captures/checks exist
REPETITION_PENALTY = -150

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 2000000,
}

# Simple piece-square tables so quiet moves develop pieces and control the center
PAWN_PST = [
     0,  0,  0,  0,  0,  0,  0,  0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
     5,  5, 10, 25, 25, 10,  5,  5,
     0,  0,  0, 20, 20,  0,  0,  0,
     5, -5,-10,  0,  0,-10, -5,  5,
     5, 10, 10,-20,-20, 10, 10,  5,
     0,  0,  0,  0,  0,  0,  0,  0,
]

KNIGHT_PST = [
    -50,-40,-30,-30,-30,-30,-40,-50,
    -40,-20,  0,  0,  0,  0,-20,-40,
    -30,  0, 10, 15, 15, 10,  0,-30,
    -30,  5, 15, 20, 20, 15,  5,-30,
    -30,  0, 15, 20, 20, 15,  0,-30,
    -30,  5, 10, 15, 15, 10,  5,-30,
    -40,-20,  0,  5,  5,  0,-20,-40,
    -50,-40,-30,-30,-30,-30,-40,-50,
]

BISHOP_PST = [
    -20,-10,-10,-10,-10,-10,-10,-20,
    -10,  0,  0,  0,  0,  0,  0,-10,
    -10,  0,  5, 10, 10,  5,  0,-10,
    -10,  5,  5, 10, 10,  5,  5,-10,
    -10,  0, 10, 10, 10, 10,  0,-10,
    -10, 10, 10, 10, 10, 10, 10,-10,
    -10,  5,  0,  0,  0,  0,  5,-10,
    -20,-10,-10,-10,-10,-10,-10,-20,
]

nodes_checked = 0


def is_mopup_endgame(board: chess.Board) -> bool:
    """True when the enemy has no Knights, Bishops, Rooks, or Queens left."""
    enemy = not board.turn
    enemy_pieces = board.occupied_co[enemy] & ~board.pawns
    return enemy_pieces.bit_count() == 1


def mopup_bonus(board: chess.Board) -> int:
    """Pushes a lone enemy King to the corner and brings the friendly King closer to mate."""
    us = board.turn
    them = not us
    our_king = board.king(us)
    their_king = board.king(them)
    if our_king is None or their_king is None:
        return 0

    their_file, their_rank = chess.square_file(their_king), chess.square_rank(their_king)
    center_dist = max(3 - their_file, their_file - 4) + max(3 - their_rank, their_rank - 4)

    our_file, our_rank = chess.square_file(our_king), chess.square_rank(our_king)
    king_dist = abs(our_file - their_file) + abs(our_rank - their_rank)

    bonus = (center_dist * 20) + ((14 - king_dist) * 8)
    return bonus if us == chess.WHITE else -bonus


def king_attack_bonus(board: chess.Board) -> int:
    """Rewards aiming pieces at the enemy King's 3x3 zone so sacrifices lead to mate."""
    score = 0
    for color, sign in ((chess.WHITE, 1), (chess.BLACK, -1)):
        enemy_king = board.king(not color)
        if enemy_king is None:
            continue
        king_zone = chess.SquareSet(chess.BB_KING_ATTACKS[enemy_king])
        for sq in king_zone:
            attackers = len(board.attackers(color, sq))
            if attackers:
                score += sign * attackers * 12
    return score


def evaluate_board(board: chess.Board) -> int:
    if board.is_checkmate():
        return -99999 if board.turn == chess.WHITE else 99999
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    if board.is_repetition(3):
        return REPETITION_PENALTY if board.turn == chess.WHITE else -REPETITION_PENALTY

    score = 0
    for piece_type, value in PIECE_VALUES.items():
        score += len(board.pieces(piece_type, chess.WHITE)) * value
        score -= len(board.pieces(piece_type, chess.BLACK)) * value

    # Positional bonuses for Pawns, Knights, and Bishops
    for sq in board.pieces(chess.PAWN, chess.WHITE):
        score += PAWN_PST[chess.square_mirror(sq)]
    for sq in board.pieces(chess.PAWN, chess.BLACK):
        score -= PAWN_PST[sq]

    for sq in board.pieces(chess.KNIGHT, chess.WHITE):
        score += KNIGHT_PST[chess.square_mirror(sq)]
    for sq in board.pieces(chess.KNIGHT, chess.BLACK):
        score -= KNIGHT_PST[sq]

    for sq in board.pieces(chess.BISHOP, chess.WHITE):
        score += BISHOP_PST[chess.square_mirror(sq)]
    for sq in board.pieces(chess.BISHOP, chess.BLACK):
        score -= BISHOP_PST[sq]

    score += king_attack_bonus(board)

    if is_mopup_endgame(board):
        score += mopup_bonus(board)

    return score


def get_violent_moves(board: chess.Board) -> list[chess.Move]:
    """Returns ONLY captures, checks, promotions, and checkmates."""
    violent = [
        m for m in board.legal_moves
        if board.is_capture(m) or m.promotion is not None or board.gives_check(m)
    ]
    return sorted(
        violent,
        key=lambda m: (board.gives_check(m), board.is_capture(m), m.promotion is not None),
        reverse=True,
    )


def get_meh_moves(board: chess.Board) -> list[chess.Move]:
    """Returns ONLY non-violent moves."""
    return [
        m for m in board.legal_moves
        if not (board.is_capture(m) or m.promotion is not None or board.gives_check(m))
    ]


def tactical_alphabeta(board: chess.Board, depth: int, alpha: int, beta: int, maximizing: bool) -> int:
    """Searches forcing capture/check chains."""
    global nodes_checked
    nodes_checked += 1

    if board.is_game_over():
        return evaluate_board(board)

    violent_moves = get_violent_moves(board)
    if depth == 0 or not violent_moves:
        return evaluate_board(board)

    if maximizing:
        best_score = evaluate_board(board)
        if best_score > alpha:
            alpha = best_score
        for move in violent_moves:
            board.push(move)
            score = tactical_alphabeta(board, depth - 1, alpha, beta, False)
            board.pop()
            if score > best_score:
                best_score = score
            if best_score > alpha:
                alpha = best_score
            if beta <= alpha:
                break
        return best_score
    else:
        best_score = evaluate_board(board)
        if best_score < beta:
            beta = best_score
        for move in violent_moves:
            board.push(move)
            score = tactical_alphabeta(board, depth - 1, alpha, beta, True)
            board.pop()
            if score < best_score:
                best_score = score
            if best_score < beta:
                beta = best_score
            if beta <= alpha:
                break
        return best_score


def quiet_alphabeta(board: chess.Board, depth: int, alpha: int, beta: int, maximizing: bool) -> int:
    """Full-width search with tactical finish used when no immediate violent move exists or in mop-up endgames."""
    global nodes_checked
    nodes_checked += 1

    if board.is_game_over():
        return evaluate_board(board)

    if depth == 0:
        return tactical_alphabeta(board, 2, alpha, beta, maximizing)

    moves = sorted(
        board.legal_moves,
        key=lambda m: (board.is_capture(m), board.gives_check(m), m.promotion is not None),
        reverse=True,
    )

    if maximizing:
        best_score = -999999
        for move in moves:
            board.push(move)
            score = quiet_alphabeta(board, depth - 1, alpha, beta, False)
            board.pop()
            if score > best_score:
                best_score = score
            if best_score > alpha:
                alpha = best_score
            if beta <= alpha:
                break
        return best_score
    else:
        best_score = 999999
        for move in moves:
            board.push(move)
            score = quiet_alphabeta(board, depth - 1, alpha, beta, True)
            board.pop()
            if score < best_score:
                best_score = score
            if best_score < beta:
                beta = best_score
            if beta <= alpha:
                break
        return best_score


def choose_best_move(board: chess.Board, depth: int) -> chess.Move:
    global nodes_checked
    nodes_checked = 0
    start_time = time.time()

    maximizing = board.turn == chess.WHITE
    best_move = None
    best_score = -999999 if maximizing else 999999
    alpha = -999999
    beta = 999999

    violent_moves = get_violent_moves(board)
    mopup = is_mopup_endgame(board)

    if violent_moves and not mopup:
        # RULE 1: Violent moves exist and opponent still has pieces -> MUST pick the best violent move!
        for move in violent_moves:
            board.push(move)
            score = tactical_alphabeta(board, depth - 1, alpha, beta, not maximizing)
            board.pop()

            if maximizing:
                if score > best_score:
                    best_score = score
                    best_move = move
                if best_score > alpha:
                    alpha = best_score
            else:
                if score < best_score:
                    best_score = score
                    best_move = move
                if best_score < beta:
                    beta = best_score
        print(f"info string {random.choice(seek)}", flush=True)
    else:
        # RULE 2: No violent moves exist OR opponent is down to a lone King -> use full search to develop/checkmate
        candidate_moves = list(board.legal_moves) if mopup else get_meh_moves(board)
        random.shuffle(candidate_moves)
        q_depth = min(depth, 3 if mopup else QUIET_DEPTH)

        for move in candidate_moves:
            board.push(move)
            score = quiet_alphabeta(board, q_depth - 1, alpha, beta, not maximizing)
            board.pop()

            if maximizing:
                if score > best_score:
                    best_score = score
                    best_move = move
                if best_score > alpha:
                    alpha = best_score
            else:
                if score < best_score:
                    best_score = score
                    best_move = move
                if best_score < beta:
                    beta = best_score
        print(f"info string {random.choice(hide)}", flush=True)

    elapsed_ms = max(1, int((time.time() - start_time) * 1000))
    nps = int(nodes_checked / (elapsed_ms / 1000))
    perspective_score = best_score if maximizing else -best_score

    print(
        f"info depth {depth} nodes {nodes_checked} time {elapsed_ms} "
        f"nps {nps} score cp {perspective_score} pv {best_move.uci()}",
        flush=True,
    )
    return best_move


def parse_position(board: chess.Board, tokens: list[str]) -> None:
    if "startpos" in tokens:
        board.reset()
        moves_idx = tokens.index("moves") + 1 if "moves" in tokens else len(tokens)
    elif "fen" in tokens:
        fen_start = tokens.index("fen") + 1
        fen_end = tokens.index("moves") if "moves" in tokens else len(tokens)
        board.set_fen(" ".join(tokens[fen_start:fen_end]))
        moves_idx = fen_end + 1 if "moves" in tokens else len(tokens)
    else:
        return

    for uci_move in tokens[moves_idx:]:
        board.push_uci(uci_move)


def uci_loop() -> None:
    board = chess.Board()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        tokens = line.split()
        cmd = tokens[0]

        if cmd == "uci":
            print("id name Milkfish", flush=True)
            print("id author jhfhngj", flush=True)
            print("uciok", flush=True)

        elif cmd == "isready":
            print("readyok", flush=True)

        elif cmd == "ucinewgame":
            board.reset()

        elif cmd == "position":
            parse_position(board, tokens)

        elif cmd == "go":
            search_depth = DEFAULT_DEPTH
            if "depth" in tokens:
                search_depth = int(tokens[tokens.index("depth") + 1])
            best_move = choose_best_move(board, search_depth)
            print(f"bestmove {best_move.uci()}", flush=True)

        elif cmd == "quit":
            break


if __name__ == "__main__":
    uci_loop()
