\* AI: 三目並べ (3x3 2次元配列版) の TLA+ 仕様
---- MODULE TicTacToe ----
EXTENDS Integers, FiniteSets

Rows == 1..3
Cols == 1..3
Coords == Rows \X Cols
Players == {"X", "O"}
Empty == "_"

Lines == {
    {<<1, 1>>, <<1, 2>>, <<1, 3>>},
    {<<2, 1>>, <<2, 2>>, <<2, 3>>},
    {<<3, 1>>, <<3, 2>>, <<3, 3>>},
    {<<1, 1>>, <<2, 1>>, <<3, 1>>},
    {<<1, 2>>, <<2, 2>>, <<3, 2>>},
    {<<1, 3>>, <<2, 3>>, <<3, 3>>},
    {<<1, 1>>, <<2, 2>>, <<3, 3>>},
    {<<1, 3>>, <<2, 2>>, <<3, 1>>}
}

VARIABLES
    board,  \* [Rows -> [Cols -> Players \cup {Empty}]] (3x3 2次元配列)
    turn    \* 現在の手番 ("X" が先手)

vars == <<board, turn>>

Other(p) == IF p = "X" THEN "O" ELSE "X"

HasWon(b, p) ==
    \E line \in Lines : \A pos \in line : b[pos[1]][pos[2]] = p

Winner(b) ==
    IF HasWon(b, "X") THEN "X"
    ELSE IF HasWon(b, "O") THEN "O"
    ELSE "NONE"

IsFull(b) ==
    \A r \in Rows, c \in Cols : b[r][c] # Empty

IsDraw(b) ==
    IsFull(b) /\ ~HasWon(b, "X") /\ ~HasWon(b, "O")

GameOver(b) ==
    HasWon(b, "X") \/ HasWon(b, "O") \/ IsFull(b)

LegalMoves(b) ==
    IF GameOver(b) THEN {}
    ELSE { <<r, c>> \in Coords : b[r][c] = Empty }

Status(b) ==
    IF HasWon(b, "X") THEN "X_WIN"
    ELSE IF HasWon(b, "O") THEN "O_WIN"
    ELSE IF IsFull(b) THEN "DRAW"
    ELSE "PLAYING"

CurrentStatus == Status(board)
CurrentLegalMoves == LegalMoves(board)

Count(b, p) ==
    Cardinality({ <<r, c>> \in Coords : b[r][c] = p })

\* --- 状態遷移 ---

Init ==
    /\ board = << <<Empty, Empty, Empty>>,
                  <<Empty, Empty, Empty>>,
                  <<Empty, Empty, Empty>> >>
    /\ turn = "X"

Move(r, c) ==
    /\ ~GameOver(board)
    /\ board[r][c] = Empty
    /\ board' = [board EXCEPT ![r][c] = turn]
    /\ turn' = Other(turn)

Done ==
    /\ GameOver(board)
    /\ UNCHANGED vars

Next ==
    \/ \E r \in Rows, c \in Cols : Move(r, c)
    \/ Done

Spec == Init /\ [][Next]_vars

\* --- 不変条件 ---

TypeOK ==
    /\ board \in [Rows -> [Cols -> Players \cup {Empty}]]
    /\ turn \in Players

TurnOrder ==
    /\ (turn = "X" => Count(board, "X") = Count(board, "O"))
    /\ (turn = "O" => Count(board, "X") = Count(board, "O") + 1)

NoBothWin ==
    ~(HasWon(board, "X") /\ HasWon(board, "O"))

WinnerMovedLast ==
    /\ (HasWon(board, "X") => turn = "O")
    /\ (HasWon(board, "O") => turn = "X")

LegalMovesConsistent ==
    (LegalMoves(board) = {}) <=> GameOver(board)

====
