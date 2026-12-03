import { Suspense } from "react";

import { HomeClient } from "@/components/customer-flow";

export default function ShopDirectUploadPage() {
  return (
    <Suspense
      fallback={
        <div className="py-12 text-center text-sm text-muted-foreground">
          Loading print upload page...
        </div>
      }
    >
      <HomeClient />
    </Suspense>
  );
}
