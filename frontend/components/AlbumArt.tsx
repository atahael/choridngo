export function AlbumArt({ mini = false }: { mini?: boolean }) {
  return (
    <div
      className={"album-art " + (mini ? "mini" : "")}
      role="img"
      aria-label="Original artwork for Afterglow"
    >
      <div className="orb orb-one" />
      <div className="orb orb-two" />
      <div className="album-lines">
        {Array.from({ length: 16 }, (_, i) => (
          <i key={i} style={{ transform: `rotate(${-37 + i * 4}deg)` }} />
        ))}
      </div>
      <span className="album-top">CHORIDNGO SESSIONS / 001</span>
      <div className="album-title">
        after
        <br />
        glow<span>AN ORIGINAL COMPOSITION</span>
      </div>
      <span className="album-bottom">STAY CURIOUS. KEEP PLAYING.</span>
    </div>
  );
}
