import "@fontsource-variable/archivo/wdth.css";
import "./styles/tokens.css";
import "./styles/base.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createBrowserRouter } from "react-router";

import { ApiError } from "./api/client";
import { Shell } from "./app/Shell";
import { Message } from "./components/ui";
import { AlertsPage } from "./features/alerts/AlertsPage";
import { DevicePage } from "./features/device/DevicePage";
import { LabelPage } from "./features/label/LabelPage";
import { LivePage } from "./features/live/LivePage";
import { ModelPage } from "./features/model/ModelPage";
import { HistoryPage } from "./features/sessions/HistoryPage";
import { SessionPage } from "./features/sessions/SessionPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Polling already retries; a 4xx answer will not change by asking again.
      retry: (failures, error) => failures < 1 && !(error instanceof ApiError),
      networkMode: "always", // localhost works without internet
    },
    mutations: { networkMode: "always" },
  },
});

const router = createBrowserRouter([
  {
    element: <Shell />,
    children: [
      { index: true, element: <LivePage /> },
      { path: "history", element: <HistoryPage /> },
      { path: "history/:id", element: <SessionPage /> },
      { path: "label", element: <LabelPage /> },
      { path: "alerts", element: <AlertsPage /> },
      { path: "model", element: <ModelPage /> },
      { path: "device", element: <DevicePage /> },
      { path: "*", element: <Message title="Page not found">Choose a page above.</Message> },
    ],
  },
]);

const root = document.getElementById("root");
if (!root) throw new Error("#root is missing from index.html");
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
