"use client";
import type { AnchorHTMLAttributes, MouseEvent } from "react";
import { HOSTED } from "@/lib/base";
import { signIn, signInHref } from "@/lib/me";

/** "Sign in with Google" link: goes to the server's sign-in page, or opens Google's window on the hosted site. */
export function SignInLink({ next, onClick, ...rest }: { next: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  const click = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e);
    if (HOSTED) { e.preventDefault(); void signIn(next); }
  };
  return <a href={HOSTED ? "#sign-in" : signInHref(next)} onClick={click} {...rest} />;
}
