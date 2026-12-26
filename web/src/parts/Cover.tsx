/** The small photo, or a tile with the title and its creators. */
export function Cover({
  photo,
  name,
  creators,
  large = false,
}: {
  photo: string | null;
  name: string;
  creators?: string;
  large?: boolean;
}) {
  const className = large ? "cover large" : "cover";
  if (photo) {
    const size = large ? "large" : "small";
    return (
      <img
        className={className}
        src={`/api/v1/photos/${photo}?size=${size}`}
        alt={`Cover of ${name}`}
        loading="lazy"
      />
    );
  }
  return (
    <span className={`${className} tile`} aria-hidden="true">
      <b>{name}</b>
      {creators ? <span>{creators}</span> : null}
    </span>
  );
}
