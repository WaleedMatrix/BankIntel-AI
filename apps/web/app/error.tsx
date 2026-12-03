"use client";

import { Empty } from "@/components/ui";

export default function WorkspaceError({ reset }: { reset: () => void }) {
  return <div role="alert">
    <Empty title="The workspace view could not be opened" description="Retry to reload the recorded view."
      action={<button className="button primary mt-2" onClick={reset}>Retry view</button>} />
  </div>;
}
