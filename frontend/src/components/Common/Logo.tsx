import { Link } from "@tanstack/react-router"

import { cn } from "@/lib/utils"
interface LogoProps {
  className?: string
  asLink?: boolean
}

export function Logo({
  className,
  asLink = true,
}: LogoProps) {
  const content = <span className={cn("font-semibold text-blue-700", className)}>物流工作台</span>

  if (!asLink) {
    return content
  }

  return <Link to="/">{content}</Link>
}
