type Run = { created: string; kind: string };
export default function Charts({
  rows,
  latest,
  types,
}: {
  rows: Run[];
  latest: Run[];
  types: string[];
}) {
  const day = (d: Date) =>
    d.toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
  const dates = Array.from({ length: 7 }, (_, i) =>
    day(new Date(Date.now() - (6 - i) * 86400000)),
  );
  const counts = dates.map(
    (d) => rows.filter((x) => day(new Date(x.created)) === d).length,
  );
  const colors = ["#1463d8", "#05a795", "#e9a03b", "#8854cf", "#e56374"];
  let start = 0;
  const groups = types.map((name, i) => {
    const n = latest.filter((x) => x.kind === name).length,
      from = start;
    start += (100 * n) / (latest.length || 1);
    return { name, n, color: colors[i % colors.length], from, to: start };
  });
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <section>
        <h3>
          최근 7일 검증 추이{" "}
          <small className="float-right text-slate-500">재검증 포함 · 건</small>
        </h3>
        <div className="flex h-44 gap-2 items-end">
          {counts.map((n, i) => (
            <div
              key={i}
              className="flex flex-1 flex-col gap-2 items-center text-xs"
            >
              <b>{n}</b>
              <div
                className="chartbar"
                style={{
                  animationDelay: i * 50 + "ms",
                  height: Math.max(3, (n * 120) / Math.max(1, ...counts)),
                  background: n ? (i === 6 ? "#0c9485" : "#5088dc") : "#dae5ef",
                }}
              />
              <span>{dates[i].slice(5).replace("-", "/")}</span>
            </div>
          ))}
        </div>
      </section>
      <section>
        <h3>
          문서 유형별 비중{" "}
          <small className="float-right text-slate-500">최신 버전 기준</small>
        </h3>
        <div className="flex flex-wrap items-center justify-around gap-5 min-h-44">
          <div
            className="grid place-items-center rounded-full size-36"
            style={{
              background: latest.length
                ? "conic-gradient(" +
                  groups
                    .map((g) => g.color + " " + g.from + "% " + g.to + "%")
                    .join(",") +
                  ")"
                : "#edf2f7",
            }}
          >
            <strong className="rounded-full bg-white size-26 grid place-items-center text-2xl">
              {latest.length}건
            </strong>
          </div>
          <div className="space-y-2">
            {groups.map((g) => (
              <div className="flex gap-3 items-center" key={g.name}>
                <i
                  className="size-2 rounded-full"
                  style={{ background: g.color }}
                />
                {g.name}
                <b className="ml-auto">{g.n}</b>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
