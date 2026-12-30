import "@fontsource-variable/anek-latin/wght.css";
import "@fontsource-variable/anek-devanagari/wght.css";
import "./styles.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { ApiError } from "./lib/api";
import { SessionProvider } from "./lib/session";
import { router } from "./routes";
import { FeedbackProvider } from "./ui/feedback";

const client = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 20_000, refetchOnWindowFocus: true, retry: (count, error) => count < 2 && (!(error instanceof ApiError) || error.status === 0 || error.status >= 500) },
  },
});

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <FeedbackProvider>
        <SessionProvider>
          <RouterProvider router={router} />
        </SessionProvider>
      </FeedbackProvider>
    </QueryClientProvider>
  </StrictMode>,
);
