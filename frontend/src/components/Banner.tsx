// Service-down banner naming the failing dependency from the 503 detail.
export default function Banner({ detail }: { detail: string }) {
  if (!detail) return null;
  return <div role="alert" className="banner">Service unavailable: {detail}</div>;
}
