/** Tokens TESS pour React Native — valeurs numeriques, couleurs partagees avec le web */

import { tessColors, tessScale, type Priority } from "./tokens";

export { type Priority };

export const tessNativeTokens = {
  colors: tessColors,
  radius: tessScale.radius,
  spacing: tessScale.spacing,
  font: {
    sizeXs: tessScale.fontSize.xs,
    sizeSm: tessScale.fontSize.sm,
    sizeMd: tessScale.fontSize.md,
    sizeLg: tessScale.fontSize.lg,
    sizeXl: tessScale.fontSize.xl,
    weight: tessScale.fontWeight,
    lineHeight: tessScale.lineHeight,
  },
  glass: {
    intensity: 40,
    tint: "dark" as const,
  },
  zIndex: tessScale.zIndex,
  component: {
    button: {
      heightSm: 28,
      heightMd: 36,
      heightLg: 44,
      paddingXSm: 12,
      paddingXMd: 16,
      paddingXLg: 20,
    },
    input: {
      height: 40,
      paddingX: 14,
      paddingY: 10,
    },
    iconButton: {
      size: 44,
    },
  },
} as const;

/** Alias retrocompatible avec tess-mobile */
export const tessTokens = tessNativeTokens;

export type TessNativeTokens = typeof tessNativeTokens;
