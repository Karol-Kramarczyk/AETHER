import type { ComponentProps, RefObject } from "react";
import { AetherSpaceView } from "./AetherSpaceView";
import { ArStore } from "./store";
import { createDefaultRegistry } from "./windows";

const REGISTRY = createDefaultRegistry();

/** Entry point of the separately loaded part. The caller keeps the store, so open windows survive leaving the view. */
export default function LazyAetherSpace({
  storeRef,
  ...props
}: Omit<ComponentProps<typeof AetherSpaceView>, "store" | "registry"> & { storeRef: RefObject<ArStore | null> }) {
  storeRef.current ??= new ArStore(REGISTRY);
  return <AetherSpaceView {...props} store={storeRef.current} registry={REGISTRY} />;
}
