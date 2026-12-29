import { StoreShell, type StoreProps } from "./StoreShell";

/** The Store on a phone: title, search and sections on top, then one page. */
export function MobileStore(props: StoreProps) {
  return <StoreShell {...props} phone />;
}

export default MobileStore;
