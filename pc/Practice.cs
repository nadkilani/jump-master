using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media.Imaging;

// The name Jump Master shows for the window it shares (App.cs AppTitle reads it from the file).
[assembly: System.Reflection.AssemblyTitle("Jump Master practice")]
[assembly: System.Reflection.AssemblyProduct("Jump Master")]

// Separate process so Local commands can use the same capture, identity
// checks and consent dialogs as it does for any other Windows application.
static class PracticeWindow {
    [STAThread] static int Main(string[] args) {
        var app = new Application();
        Window window;
        using (var stream = typeof(PracticeWindow).Assembly.GetManifestResourceStream("Practice.xaml"))
            window = (Window)XamlReader.Load(stream);
        Theme.Install(window.Resources);   // the app's palette, dark or light as Windows is
        var area = SystemParameters.WorkArea;
        window.Height = Math.Min(area.Height, window.Height);
        window.Left = Math.Max(area.Left, area.Right - window.Width - 18);
        window.Top = Math.Max(area.Top, area.Top + (area.Height - window.Height) / 2);
        var count = (TextBlock)window.FindName("Count");
        var receipt = (TextBlock)window.FindName("Receipt");
        int stars = 0, sends = 0;
        bool check = args.Length == 1 && args[0] == "--check";
        Action<string> trace = value => { if (check) Console.WriteLine(value); };
        ((Button)window.FindName("Star")).Click += delegate {
            stars++;
            count.Text = stars + (stars == 1 ? " star" : " stars");
            trace(count.Text);
        };
        ((Button)window.FindName("Send")).Click += delegate {
            receipt.Text = "Practice receipt #" + (++sends) + "   ·   " + count.Text;
            trace("receipt " + sends);
        };
        ((Button)window.FindName("Reset")).Click += delegate {
            stars = sends = 0;
            count.Text = "0 stars";
            receipt.Text = "No practice sends yet";
            trace("reset");
        };
        window.ContentRendered += delegate {
            if (!check) return;
            // Only the sample's client area, never a desktop capture.
            var surface = (FrameworkElement)window.Content;
            var image = new RenderTargetBitmap((int)surface.ActualWidth, (int)surface.ActualHeight,
                                               96, 96, System.Windows.Media.PixelFormats.Pbgra32);
            image.Render(surface);
            var png = new PngBitmapEncoder();
            png.Frames.Add(BitmapFrame.Create(image));
            using (var file = System.IO.File.Create("practice.png")) png.Save(file);
            trace("ready");
        };
        return app.Run(window);
    }
}
