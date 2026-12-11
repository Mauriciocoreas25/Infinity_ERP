using FerreteriaLaCarmenza.DesktopApp.Components;
using FerreteriaLaCarmenza.Infrastructure.Offline;
using FerreteriaLaCarmenza.Infrastructure.Printing;
using FerreteriaLaCarmenza.Infrastructure.Services;
using Microsoft.AspNetCore.Components.WebView.WindowsForms;
using Microsoft.Extensions.DependencyInjection;

namespace FerreteriaLaCarmenza.DesktopApp;

public sealed class MainForm : Form
{
    public MainForm()
    {
        Text = "Ferretería La Carmenza";
        WindowState = FormWindowState.Maximized;
        MinimumSize = new Size(1180, 720);
        BackColor = Color.FromArgb(0xE4, 0xDC, 0xCB);

        var services = new ServiceCollection();
        services.AddWindowsFormsBlazorWebView();
        services.AddSingleton<OfflineSyncDatabase>();
        services.AddSingleton<ApiClientService>();
        services.AddSingleton<ThermalPrintService>();

        var blazorWebView = new BlazorWebView
        {
            Dock = DockStyle.Fill,
            BackColor = BackColor,
            HostPage = @"wwwroot\index.html",
            Services = services.BuildServiceProvider()
        };
        blazorWebView.RootComponents.Add<Routes>("#app");

        Controls.Add(blazorWebView);
    }
}
