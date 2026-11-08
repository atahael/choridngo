import Link from "next/link";
export function Brand() {
  return (
    <Link href="/" className="brand" aria-label="Choridngo home">
      <span className="brand-icon" aria-hidden="true">
        <i />
        <i />
        <i />
        <i />
        <i />
      </span>
      choridngo<span className="brand-dot">.</span>
    </Link>
  );
}
