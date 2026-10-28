import { TelephonyProvider } from "./provider.interface";
import { MockProvider } from "./mock.provider";
import { ExotelProvider } from "./exotel.provider";
import { ExotelStreamProvider } from "./exotel_stream.provider";
import { TwilioStreamProvider } from "./twilio_stream.provider";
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
    case "exotel_stream":
      return new ExotelStreamProvider();
    case "twilio_stream":
      return new TwilioStreamProvider();
    case "vobiz_stream":
      return new VobizStreamProvider();
    case "exotel":
      return new ExotelProvider();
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
