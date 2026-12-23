# Creates what is missing and leaves the rest alone, so it is safe to run again. See provision.sh.
alias Plausible.{Auth, Goals, Props, Repo, Site, Sites, Teams}

dir = "/tmp/provision"
spec = Jason.decode!(File.read!("#{dir}/site.json"))
admin = Jason.decode!(File.read!("#{dir}/admin.json"))

user =
  Repo.get_by(Auth.User, email: admin["email"]) ||
    %{name: "Admin", email: admin["email"], password: admin["password"]}
    |> Auth.User.new()
    |> Repo.insert!()

site =
  case Repo.get_by(Site, domain: spec["domain"]) do
    nil ->
      {:ok, %{site: site}} =
        Sites.create(user, %{"domain" => spec["domain"], "timezone" => spec["timezone"]})

      site

    site ->
      site
  end

for name <- spec["goals"] do
  {:ok, _} = Goals.find_or_create(site, %{"goal_type" => "event", "event_name" => name})
end

missing = spec["props"] -- (site.allowed_event_props || [])
if missing != [], do: {:ok, _} = Props.allow(site, missing)

{:ok, team} = Teams.get_or_create(user)

if !Repo.get_by(Auth.ApiKey, user_id: user.id, name: "automation") do
  {:ok, _} = Auth.create_stats_api_key(user, team, "automation", admin["api_key"])
end

script = PlausibleWeb.Tracker.get_or_create_tracker_script_configuration!(site)
site = Repo.reload!(site)

IO.puts(
  "site=#{site.domain} goals=#{Goals.count(site)} props=#{length(site.allowed_event_props)} " <>
    "script=/js/#{script.id}.js"
)
