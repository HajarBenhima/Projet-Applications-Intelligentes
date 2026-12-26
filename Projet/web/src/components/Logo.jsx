import { HardHat } from "lucide-react";

export default function Logo({ size = "md" }) {
  return (
    <div className={`logo logo-${size}`}>
      <span className="logo-mark"><HardHat aria-hidden="true" /></span>
      <span className="logo-text">Safety</span>
    </div>
  );
}
