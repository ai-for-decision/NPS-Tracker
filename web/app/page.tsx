import { Suspense } from "react";
import Screener from "@/components/Screener";

export default function Home() {
  return (
    <Suspense fallback={<div className="p-4 text-muted">Loading…</div>}>
      <Screener />
    </Suspense>
  );
}
