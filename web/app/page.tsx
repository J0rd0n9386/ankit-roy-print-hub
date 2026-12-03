import { Suspense } from "react";

import { HomeClient } from "@/components/customer-flow";

export default function HomePage() {
  return (
    <Suspense
      fallback={
        <div className="py-12 text-center text-sm text-muted-foreground">
          Loading Ankit Roy Print...
        </div>
      }
    >
      <HomeClient />
    </Suspense>
  );
}
