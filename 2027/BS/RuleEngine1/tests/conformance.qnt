// 🤖 AI 生成: 評価器の突き合わせ用。組み込み演算の結果を公式の評価器と比べるための式の一覧
// (局面は整数 1 個。observe の結果を公式シミュレータのトレースに残し、サーバー側の評価結果と比べる)
module conformance {
  type State = int
  pure def initial(seed: int): State = seed % 5
  pure def choices(s: State): List[int] = if (s < 14) [1, 2, 3] else []
  pure def nextState(s: State, c: int): State = s + c
  pure def actor(s: State): int = if (s < 14) 0 else -1
  pure def winner(s: State): int = -1

  type Opt = Some(int) | None
  type Shape = Circle(int) | Rect({ w: int, h: int }) | Dot

  pure def inc(x: int): int = x + 1
  pure def twice(g: int => int, x: int): int = g(g(x))
  pure def orZero(o: Opt): int = match o { | Some(v) => v | None => 0 }
  pure def area(sh: Shape): int = match sh { | Circle(r) => 3 * r * r | Rect(d) => d.w * d.h | _ => 0 }

  pure def ints(s: int): List[int] = [
    s + 3,
    s - 10,
    s * 7,
    (s - 7) / 2,
    (s - 7) % 3,
    (7 - s) / (-2),
    (7 - s) % (-2),
    2^s,
    (-3)^3,
    -s,
    Set(1, 2, s).size(),
    [1, 2, 3].length(),
    [5, 6, s].head(),
    [5, 6, s][2],
    (1, "x", s)._3,
    { a: s, b: 2 }.a,
    Set(s).getOnlyElement(),
    Map(1 -> s, 2 -> 5).get(1),
    [1, 2, 3].foldl(s, (a, x) => a * 2 + x),
    Set(1, 2, 3).fold(s, (a, x) => a + x),
    if (s > 3) 1 else 2,
    orZero(Some(s)),
    orZero(None),
    area(Circle(s)),
    area(Rect({ w: s, h: 2 })),
    area(Dot),
    twice(inc, s),
    twice(x => x * 2, s),
    { def h(y) = y * s  val z = h(2)  z + h(z) },
    { val boom = [s].tail().head()  if (s >= 0) 1 else boom },
    1.to(s).fold(0, (a, x) => a + x),
    tuples(Set(1, 2), Set(s, 3)).size(),
    Set(1, 2).powerset().size(),
    { a: 1, b: 2 }.fieldNames().size(),
    range(0, s).foldl(0, (a, x) => a + x * x)
  ]

  pure def bools(s: int): List[bool] = [
    s == 3, s != 3, s < 3, s <= 3, s > 3, s >= 3,
    true and (s > 1),
    false or (s > 1),
    not(s > 1),
    (s > 1) iff (s > 2),
    (s > 1) implies (s > 2),
    s >= 0 or (1 / (s - s) == 1),
    s < 0 and (1 / (s - s) == 1),
    s < 0 implies (1 / (s - s) == 1),
    Set(1, 2).contains(s),
    s.in(Set(1, 2)),
    Set(1, 2).subseteq(Set(1, 2, s)),
    Set(1, 2, s).subseteq(Set(1, 2)),
    Set(1, 2, 3).exists(x => x > s),
    Set(1, 2, 3).forall(x => x > s),
    (1, 2) == (1, s),
    [1, s] == [1, 2],
    { a: 1, b: s } == { b: 2, a: 1 },
    Set(1, s) == Set(s, 1),
    Map(1 -> s) == Map(1 -> 2),
    Some(s) == Some(2),
    None == None,
    Some(s) != None,
    Set(1, 2).isFinite(),
    "a" == "a",
    "a" != "b",
    and { s > 0, s < 10 },
    or { s < 0, s > 5 }
  ]

  pure def sets(s: int): List[Set[int]] = [
    Set(3, 1, 2).union(Set(s, 0)),
    Set(3, 1, 2).intersect(Set(s, 2)),
    Set(3, 1, 2).exclude(Set(s, 2)),
    Set(1, 2, 3, 4).filter(x => x > s),
    Set(1, 2, 3, 4).map(x => (x + s) % 3),
    1.to(s),
    s.to(1),
    Set(Set(1, s), Set(2, 3)).flatten(),
    [4, 5, 6].indices(),
    Map(1 -> 2, s -> 4).keys(),
    Set(1, 2).powerset().map(x => x.size() + s),
    tuples(Set(1, 2), Set(s, 3)).map(((a, b)) => a * 10 + b),
    Set(1, 2).setOfMaps(Set(s, 3)).map(m => m.get(1) * 10 + m.get(2)),
    Set(1, 2).allListsUpTo(2).map(l => l.length() * 100 + l.foldl(0, (a, x) => a * 10 + x)),
    tuples(Set(1), Set(2), Set(s)).map(t => t._1 + t._2 + t._3)
  ]

  pure def lists(s: int): List[List[int]] = [
    [1, 2].append(s),
    [1, 2].concat([s, 4]),
    [1, 2, s].tail(),
    [1, 2, 3, s].slice(1, 3),
    [1, 2, 3].slice(3, 3),
    [1, 2, 3].replaceAt(1, s),
    range(s, s + 3),
    range(5, 2),
    [3, 1, 2, s].select(x => x > 1),
    [3, 1, 2].foldl([], (acc, x) => [x + s].concat(acc)),
    []
  ]

  pure def maps(s: int): List[int -> int] = [
    Map(1 -> s, 2 -> 3),
    Map(1 -> s, 2 -> 3).put(3, 4),
    Map(1 -> s, 2 -> 3).put(1, 9),
    Map(1 -> s, 2 -> 3).set(1, 7),
    Map(1 -> s, 2 -> 3).setBy(2, x => x + s),
    Set(1, 2).mapBy(x => x * s),
    Set((1, s), (2, 3)).setToMap(),
    Map(1 -> 5, 1 -> s),
    Map()
  ]

  type Misc = {
    t: (int, str, bool),
    r: { a: int, b: str },
    v: List[Opt],
    sr: Set[{ k: int, n: str }],
    mt: (int, str) -> Set[int],
    ss: Set[Set[int]],
    sl: Set[List[int]],
    names: Set[str],
    sb: Set[bool],
    shapes: List[Shape],
    strs: List[str]
  }

  pure def misc(s: int): Misc = {
    t: (s, "x", s > 2),
    r: { a: s, b: "y" }.with("a", 5),
    v: [Some(s), None],
    sr: Set({ k: 1, n: "b" }, { k: s, n: "a" }),
    mt: Map((1, "a") -> Set(s), (0, "b") -> Set()),
    ss: Set(Set(s), Set(), Set(1, 2)),
    sl: Set([s, 1], [1], []),
    names: { b: 1, a: 2 }.fieldNames(),
    sb: Set(s > 2, true),
    shapes: [Circle(s), Rect({ w: 1, h: s }), Dot],
    strs: ["力 {0}", "a b", ""]
  }

  type Obs = {
    ints: List[int], bools: List[bool], sets: List[Set[int]], lists: List[List[int]],
    maps: List[int -> int], misc: Misc
  }

  pure def observe(s: State): Obs =
    { ints: ints(s), bools: bools(s), sets: sets(s), lists: lists(s), maps: maps(s), misc: misc(s) }

  var st: State
  var obs: Obs

  action init = {
    nondet seed = oneOf(0.to(20))
    val s = initial(seed)
    all { st' = s, obs' = observe(s) }
  }

  action step = any {
    all { choices(st).length() == 0, st' = st, obs' = obs },
    {
      nondet i = oneOf(choices(st).indices())
      val n = nextState(st, choices(st)[i])
      all { st' = n, obs' = observe(n) }
    },
  }
}
