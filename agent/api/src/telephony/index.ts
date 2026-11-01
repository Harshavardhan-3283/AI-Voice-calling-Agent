import { TelephonyProvider } from "./provider.interface";
import { MockProvider } from "./mock.provider";
import { VobizStreamProvider } from "./vobiz_stream.provider";
import { PlivoProvider } from "./plivo.provider";
import { config } from "../config";

let activeProviderInstance: TelephonyProvider | null = null;

export function getTelephonyProvider(overrideType?: string): TelephonyProvider {
  if (!overrideType && activeProviderInstance) {
    return activeProviderInstance;
  }
  const providerType = (overrideType || config.telephonyProvider || "mock").toLowerCase();

  switch (providerType) {
    case "vobiz_stream":
      return new VobizStreamProvider();
    case "plivo":
      return new PlivoProvider();
    case "mock":
    default:
      return new MockProvider();
  }
}

export function setTelephonyProvider(provider: TelephonyProvider): void {
  activeProviderInstance = provider;
}
