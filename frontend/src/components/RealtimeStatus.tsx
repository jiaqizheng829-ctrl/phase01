import { useEffect, useState } from "react";

import {
  getRealtimeStatus,
  subscribeRealtimeStatus,
} from "../services/realtime";

export default function RealtimeStatus() {
  const [status, setStatus] = useState(getRealtimeStatus);

  useEffect(() => {
    return subscribeRealtimeStatus(setStatus);
  }, []);

  const colors = {
    connected: "text-emerald-400",
    connecting: "text-amber-400",
    down: "text-rose-400",
  };

  return (
    <p role="status" className={`text-sm ${colors[status]}`}>
      WS: {status}
    </p>
  );
}