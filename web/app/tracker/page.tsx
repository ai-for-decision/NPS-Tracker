import { Suspense } from "react";
import Tracker from "@/components/Tracker";

export default function TrackerPage() {
  return (
    <Suspense fallback={<div className="p-4 text-muted">Loading…</div>}>
      <Tracker />
    </Suspense>
  );
}
