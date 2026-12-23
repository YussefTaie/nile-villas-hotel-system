export interface CreationAttempt {
  payload: string;
  key: string;
}

export function creationAttemptFor(
  previous: CreationAttempt | null, payload: string, makeKey: () => string = () => crypto.randomUUID(),
): CreationAttempt {
  return previous?.payload === payload ? previous : { payload, key: makeKey() };
}
