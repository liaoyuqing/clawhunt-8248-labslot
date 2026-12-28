export function ErrorAlert({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="error-alert" role="alert" data-testid="error-message">
      {message}
    </div>
  );
}
