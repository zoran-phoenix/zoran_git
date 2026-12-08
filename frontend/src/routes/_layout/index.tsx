import { createFileRoute } from "@tanstack/react-router"

import useAuth from "@/hooks/useAuth"

export const Route = createFileRoute("/_layout/")({
  component: Dashboard,
  head: () => ({
    meta: [
      {
        title: "物流工作台",
      },
    ],
  }),
})

function Dashboard() {
  const { user: currentUser } = useAuth()

  return (
    <div>
      <div>
        <h1 className="text-2xl truncate max-w-sm">
          你好，{currentUser?.full_name || currentUser?.email}
        </h1>
        <p className="text-muted-foreground">
          欢迎使用物流工作台
        </p>
      </div>
    </div>
  )
}
